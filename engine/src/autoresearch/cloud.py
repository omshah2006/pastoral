"""Experiment runs on Google Cloud Batch.

One run of a commit on a set of seeds is one Batch job with one task per seed, so every seed gets its own
machine. The run protocol is the same as on the Mac (``jobs.py``): ``<entrypoint> --seed N --splits ...
--out metrics.jsonl``.

Each task does four steps:

1. On the machine (as root): unpack the commit's code from the project bucket, copy held-back data if the run
   may see it, and block the experiment's user from the metadata server, which hands out the machine's
   Google credentials.
2. If the code has a ``requirements.txt``: install it into the task's folder, as the experiment's user.
3. The experiment, in a container, as an unprivileged user (uid 1000), seeing only its own folder and the
   project's cache. With ``"network": false`` in the manifest it has no network.
4. On the machine, always: copy the output, log, exit code and timing to the bucket.

So experiment code never holds a credential: it can't read other runs, the database, or held-back data it
isn't allowed to see. Machines run as one of two service accounts that can do nothing but use the buckets:
``pastoral-runner`` (the project bucket) and ``pastoral-heldout`` (also the held-back bucket, used only by
runs that may see held-back data). Your own login stays on the Mac.

The project manifest may name the machine::

    "resources": {"cpus": 4, "memory_gb": 16, "gpu": "l4", "gpus": 1, "timeout_min": 120}

Costs are estimates from on-demand list prices (``MACHINES``) times the time each task ran plus boot time.
Spot machines usually cost much less, so the estimate errs high. The daily cap counts those estimates.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import secrets
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Protocol

from .gitrepo import Repo
from .jobs import MANIFEST, RUN_POINTER, ComputeUnavailable, JobSpec, SeedOutcome, parse_metrics

log = logging.getLogger("autoresearch.cloud")

SETTINGS_FILE = "cloud.json"
SPEND_FILE = "cloud_spend.jsonl"
EXPERIMENT_UID = 1000
WORK = "/var/pastoral"  # the task's folder on the machine; /work inside the containers
BOOT_SECONDS = 90  # billed machine time before a task starts, added to every estimate
TERMINAL = {"SUCCEEDED", "FAILED", "DELETION_IN_PROGRESS"}


# ------------------------------------------------------------------ settings


@dataclass
class CloudSettings:
    enabled: bool = False  # run experiments in the cloud (when ready); off means on this Mac
    project: str = ""  # the Google Cloud project (one just for Pastoral)
    region: str = "us-central1"
    daily_cap_usd: float = 25.0  # no new cloud jobs once today's estimated spend reaches this
    max_machines: int = 16  # machines running at once, across all projects
    spot: bool = True  # Spot machines: much cheaper, can be taken back; the task is then retried
    cpus: int = 4  # the default machine, for manifests that don't name one
    memory_gb: int = 16
    timeout_min: int = 120  # the default limit for one seed
    schedule_timeout_min: int = 30  # give up on a job that has no machine after this long
    gpu_options: str = "--gpus all"  # docker flags for GPU containers
    allowed_gpus: list[str] = field(default_factory=lambda: ["l4", "a100", "h100"])  # types agents may ask for
    max_gpus: int = 8  # GPUs one run may ask for
    max_gpus_total: int = 8  # GPUs running at once, across all projects
    ready: bool = False  # setup finished and the isolation check passed
    checked_at: str | None = None
    setup_log: list[str] = field(default_factory=list)

    @property
    def bucket(self) -> str:
        return f"{self.project}-pastoral"

    @property
    def heldout_bucket(self) -> str:
        return f"{self.project}-pastoral-heldout"

    def account(self, name: str) -> str:
        return f"pastoral-{name}@{self.project}.iam.gserviceaccount.com"

    def image(self, kind: str) -> str:
        return f"{self.region}-docker.pkg.dev/{self.project}/pastoral/{kind}:v1"

    @property
    def active(self) -> bool:
        return self.enabled and self.ready and bool(self.project)

    def to_dict(self) -> dict:
        return asdict(self) | {"bucket": self.bucket if self.project else None, "active": self.active}

    @classmethod
    def from_dict(cls, raw: dict) -> "CloudSettings":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in raw.items() if k in known})

    @classmethod
    def load(cls, home: Path) -> "CloudSettings":
        path = Path(home) / SETTINGS_FILE
        try:
            return cls.from_dict(json.loads(path.read_text()))
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, home: Path) -> None:
        path = Path(home) / SETTINGS_FILE
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n")
        tmp.replace(path)


PROJECT_ID = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")


def validate(changes: dict, current: CloudSettings) -> CloudSettings:
    """Apply settings from the app. Changing the project or region means setup has to run again."""
    merged = CloudSettings.from_dict(asdict(current) | {k: v for k, v in changes.items() if k not in
                                                         ("ready", "checked_at", "setup_log")})
    if merged.project and not PROJECT_ID.match(merged.project):
        raise ValueError("a Google Cloud project ID is 6-30 lowercase letters, digits and hyphens, starting with a letter")
    if not re.match(r"^[a-z]+-[a-z]+\d+$", merged.region):
        raise ValueError(f"not a region: {merged.region!r}")
    if merged.daily_cap_usd < 0 or merged.max_machines < 1:
        raise ValueError("the daily cap can't be negative, and at least one machine must be allowed")
    unknown = [g for g in merged.allowed_gpus if g not in GPU_MACHINES]
    if unknown or len(set(merged.allowed_gpus)) != len(merged.allowed_gpus):
        raise ValueError(f"GPU types are {', '.join(GPU_MACHINES)}, each at most once")
    if not 1 <= merged.max_gpus <= 8:
        raise ValueError("a run can ask for 1 to 8 GPUs")
    if not 0 <= merged.max_gpus_total <= 1000:
        raise ValueError("GPUs at once is 0 (none) to 1000")
    if merged.cpus < 1 or merged.memory_gb < 1 or merged.timeout_min < 1:
        raise ValueError("the default machine needs at least 1 CPU, 1 GB and a 1-minute limit")
    if (merged.project, merged.region) != (current.project, current.region):
        merged.ready, merged.checked_at = False, None
    if merged.enabled and not merged.ready:
        raise ValueError("run setup before turning cloud runs on")
    return merged


# ------------------------------------------------------------------ machines


@dataclass(frozen=True)
class Machine:
    type: str
    cpus: int
    memory_gb: float
    price: float  # USD per hour, on-demand list price in us-central1 (an estimate elsewhere)
    gpu: str | None = None  # Batch accelerator type
    gpus: int = 0


def _n2(kind: str, n: int) -> Machine:
    mem = n * (4 if kind == "standard" else 8)
    return Machine(f"n2-{kind}-{n}", n, mem, round(n * 0.031611 + mem * 0.004237, 4))


CPU_MACHINES = [_n2(k, n) for k in ("standard", "highmem") for n in (2, 4, 8, 16, 32, 48, 64, 80)]
GPU_MACHINES = {
    "l4": [Machine("g2-standard-4", 4, 16, 0.7068, "nvidia-l4", 1), Machine("g2-standard-8", 8, 32, 0.8536, "nvidia-l4", 1),
           Machine("g2-standard-16", 16, 64, 1.1472, "nvidia-l4", 1), Machine("g2-standard-32", 32, 128, 1.7344, "nvidia-l4", 1),
           Machine("g2-standard-24", 24, 96, 2.0007, "nvidia-l4", 2), Machine("g2-standard-48", 48, 192, 4.0014, "nvidia-l4", 4),
           Machine("g2-standard-96", 96, 384, 8.0028, "nvidia-l4", 8)],
    "a100": [Machine("a2-highgpu-1g", 12, 85, 3.6731, "nvidia-tesla-a100", 1),
             Machine("a2-highgpu-2g", 24, 170, 7.3462, "nvidia-tesla-a100", 2),
             Machine("a2-highgpu-4g", 48, 340, 14.6924, "nvidia-tesla-a100", 4),
             Machine("a2-highgpu-8g", 96, 680, 29.3848, "nvidia-tesla-a100", 8)],
    "h100": [Machine("a3-highgpu-1g", 26, 234, 11.06, "nvidia-h100-80gb", 1),
             Machine("a3-highgpu-2g", 52, 468, 22.12, "nvidia-h100-80gb", 2),
             Machine("a3-highgpu-4g", 104, 936, 44.24, "nvidia-h100-80gb", 4),
             Machine("a3-highgpu-8g", 208, 1872, 88.49, "nvidia-h100-80gb", 8)],
}


@dataclass(frozen=True)
class Resources:
    cpus: int
    memory_gb: float
    gpu: str | None
    gpus: int
    timeout_min: int


def resources(manifest: dict, settings: CloudSettings) -> Resources:
    raw = manifest.get("resources") or {}
    if not isinstance(raw, dict):
        raise ValueError("resources must be an object")
    gpu = raw.get("gpu")
    gpu = str(gpu).lower() if gpu else None
    if gpu is not None and gpu not in GPU_MACHINES:
        raise ValueError(f"unknown gpu {gpu!r}; use one of {', '.join(GPU_MACHINES)}")
    try:
        return Resources(int(raw.get("cpus", settings.cpus)), float(raw.get("memory_gb", settings.memory_gb)), gpu,
                         int(raw.get("gpus", 1 if gpu else 0)), int(raw.get("timeout_min", settings.timeout_min)))
    except (TypeError, ValueError) as e:
        raise ValueError(f"bad resources: {e}") from e


def machine_for(res: Resources) -> Machine:
    """The cheapest machine with enough CPUs, memory and GPUs."""
    pool = GPU_MACHINES[res.gpu] if res.gpu else CPU_MACHINES
    fits = [m for m in pool if m.cpus >= res.cpus and m.memory_gb >= res.memory_gb and m.gpus == res.gpus]
    if not fits:
        options = sorted({m.gpus for m in pool}) if res.gpu else None
        what = (f"{res.gpus} {res.gpu.upper()} GPU(s) with {res.cpus} CPUs and {res.memory_gb:g} GB (GPU counts: "
                f"{', '.join(map(str, options))})" if res.gpu else f"{res.cpus} CPUs and {res.memory_gb:g} GB")
        raise ValueError(f"no machine offers {what}")
    return min(fits, key=lambda m: m.price)


# ------------------------------------------------------------------ the job


def _python(entry: list[str]) -> list[str]:
    """Projects name the Mac's interpreter; the image has its own."""
    name = Path(entry[0]).name
    if re.fullmatch(r"python(3(\.\d+)?)?", name):
        return ["python", *entry[1:]]
    if entry[0].startswith("/"):
        raise ValueError(f"the entrypoint names a path on this Mac ({entry[0]}), which cloud machines don't have")
    return entry


def job_body(settings: CloudSettings, *, job: str, code: str, seeds: list[int], splits: tuple[str, ...],
             entry: list[str], machine: Machine, timeout_min: int, network: bool, requirements: bool,
             heldout_project: str | None, cache_project: str | None, parallelism: int) -> dict:
    """The Batch job (REST JSON) for one run. ``code`` is the tarball's object name in the project bucket."""
    gpu = machine.gpu is not None
    image = settings.image("gpu" if gpu else "cpu")
    heldout = heldout_project is not None
    out = f"/mnt/disks/main/runs/{job}"
    prepare = f"""#!/bin/bash
set -euo pipefail
W={WORK}
rm -rf $W && mkdir -p $W/src $W/out $W/tmp $W/deps
SEEDS=({' '.join(map(str, seeds))})
SEED=${{SEEDS[$BATCH_TASK_INDEX]}}
echo $SEED > $W/seed
date +%s > $W/start
tar -xzf /mnt/disks/main/{code} -C $W/src
""" + (f"""if [ -d /mnt/disks/heldout/projects/{heldout_project}/data ]; then
  cp -r /mnt/disks/heldout/projects/{heldout_project}/data $W/heldout
fi
""" if heldout else "") + f"""chown -R {EXPERIMENT_UID}:{EXPERIMENT_UID} $W
# The metadata server hands out this machine's credentials: the experiment's user may not reach it,
# whether its container shares the machine's network or has its own.
iptables -I OUTPUT -m owner --uid-owner {EXPERIMENT_UID} -d 169.254.169.254 -j REJECT
iptables -I FORWARD -d 169.254.169.254 -j REJECT
"""
    upload = f"""#!/bin/bash
W={WORK}
SEED=$(cat $W/seed 2>/dev/null || echo unknown)
mkdir -p $W/out
date +%s > $W/out/end
cp $W/start $W/out/start 2>/dev/null || true
D={out}/seed$SEED
mkdir -p $D
for f in metrics.jsonl exit_code start end; do [ -f $W/out/$f ] && cp $W/out/$f $D/; done
[ -f $W/out/log.txt ] && tail -c 2000000 $W/out/log.txt > $D/log.txt
touch $D/uploaded
"""
    env = {
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONHASHSEED": "0", "PYTHONPATH": "/work/deps",
        "HOME": "/work/tmp", "TMPDIR": "/work/tmp", "AUTORESEARCH_CACHE": "/cache", "XDG_CACHE_HOME": "/cache",
        "HF_HOME": "/cache/huggingface", "TORCH_HOME": "/cache/torch",
    } | ({"AUTORESEARCH_HELDOUT": "/work/heldout"} if heldout else {})
    options = f"--user {EXPERIMENT_UID}:{EXPERIMENT_UID} --workdir /work/src" + (f" {settings.gpu_options}" if gpu else "")
    mounts = [f"{WORK}:/work", "/mnt/disks/cache:/cache"]
    args = " ".join(shlex.quote(a) for a in [*entry, "--splits", ",".join(splits), "--out", "/work/out/metrics.jsonl"])
    experiment = f"{args} --seed $(cat /work/seed) > /work/out/log.txt 2>&1; echo $? > /work/out/exit_code"
    runnables: list[dict] = [{"script": {"text": prepare}}]
    if requirements:
        runnables.append({"container": {
            "imageUri": image, "entrypoint": "/bin/sh", "options": options, "volumes": mounts,
            "commands": ["-c", "pip install --quiet --target /work/deps -r requirements.txt > /work/out/log.txt 2>&1 "
                               "|| { echo 'pip install -r requirements.txt failed' >> /work/out/log.txt; "
                               "echo 97 > /work/out/exit_code; }"]},
            "environment": {"variables": env | {"PIP_CACHE_DIR": "/cache/pip"}}})
    runnables.append({"container": {
        "imageUri": image, "entrypoint": "/bin/sh", "options": options, "volumes": mounts,
        "blockExternalNetwork": not network,
        "commands": ["-c", f"[ -f /work/out/exit_code ] && exit 0; {experiment}"]},
        "environment": {"variables": env}, "ignoreExitStatus": True, "timeout": f"{timeout_min * 60}s"})
    runnables.append({"script": {"text": upload}, "alwaysRun": True})
    cache_bucket = settings.heldout_bucket if heldout else settings.bucket
    cache_path = f"cache/{cache_project or 'shared'}" + ("" if heldout else "/open")
    fuse = ["--implicit-dirs", f"--uid={EXPERIMENT_UID}", f"--gid={EXPERIMENT_UID}", "--file-mode=664",
            "--dir-mode=775", "-o", "allow_other"]
    # No trailing slash: Batch refuses "bucket/" as possible shell injection.
    volumes = [{"gcs": {"remotePath": settings.bucket}, "mountPath": "/mnt/disks/main"},
               {"gcs": {"remotePath": f"{cache_bucket}/{cache_path}"}, "mountPath": "/mnt/disks/cache",
                "mountOptions": fuse}]
    if heldout:
        volumes.append({"gcs": {"remotePath": settings.heldout_bucket}, "mountPath": "/mnt/disks/heldout"})
    policy: dict = {"machineType": machine.type, "provisioningModel": "SPOT" if settings.spot else "STANDARD"}
    if gpu:
        policy["accelerators"] = [{"type": machine.gpu, "count": str(machine.gpus)}]
    instance: dict = {"policy": policy}
    if gpu:
        instance["installGpuDrivers"] = True
    return {
        "taskGroups": [{
            "taskCount": str(len(seeds)), "parallelism": str(parallelism),
            "taskSpec": {
                "runnables": runnables, "volumes": volumes,
                "computeResource": {"cpuMilli": str(machine.cpus * 1000), "memoryMib": str(int(machine.memory_gb * 1024 * 0.9))},
                "maxRunDuration": f"{timeout_min * 60 + 1800}s",
                # The wrapper always exits 0, so only machine failures (Spot preemption: 50001) are retried.
                "maxRetryCount": 3 if settings.spot else 1,
            },
        }],
        "allocationPolicy": {
            "instances": [instance],
            "serviceAccount": {"email": settings.account("heldout" if heldout else "runner")},
        },
        "labels": {"app": "pastoral"},
        "logsPolicy": {"destination": "CLOUD_LOGGING"},
    }


# ------------------------------------------------------------------ Google APIs


class CloudOps(Protocol):
    """The Google Cloud calls the backend makes. ``GcpRest`` is the real one; tests use a fake."""

    def put(self, bucket: str, name: str, data: bytes) -> None: ...
    def get(self, bucket: str, name: str) -> bytes | None: ...
    def exists(self, bucket: str, name: str) -> bool: ...
    def list(self, bucket: str, prefix: str) -> list[str]: ...
    def create_job(self, job_id: str, body: dict) -> str: ...
    def get_job(self, name: str) -> dict: ...
    def delete_job(self, name: str) -> None: ...


class GcpError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"{status}: {message}")
        self.status = status


GCLOUD_PLACES = ("~/google-cloud-sdk/bin", "/opt/homebrew/bin", "/usr/local/bin", "~/opt/anaconda3/bin",
                 "~/anaconda3/bin", "/opt/homebrew/share/google-cloud-sdk/bin", "/usr/local/google-cloud-sdk/bin")


def find_gcloud() -> str | None:
    """The gcloud CLI. The app starts the engine with a short PATH, so look where installers put it, then ask a
    login shell (which reads the user's profile)."""
    found = shutil.which("gcloud")
    if found:
        return found
    for place in GCLOUD_PLACES:
        path = Path(place).expanduser() / "gcloud"
        if path.is_file():
            return str(path)
    try:
        out = subprocess.run(["/bin/zsh", "-lc", "command -v gcloud"], capture_output=True, text=True, timeout=10)
        path = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else ""
        return path if path.startswith("/") else None
    except (OSError, subprocess.SubprocessError):
        return None


def _gcloud_env(exe: str) -> dict[str, str]:
    """The environment for gcloud, without the engine's own Python: older gcloud releases break on a Python
    newer than they know (``No module named 'imp'``), and the engine runs from a virtualenv first on PATH."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CLOUDSDK_CORE_PROJECT", "PYTHON")) and k != "VIRTUAL_ENV"}
    venv = os.environ.get("VIRTUAL_ENV")
    parts = [d for d in env.get("PATH", "").split(os.pathsep)
             if d and not (venv and d.startswith(venv)) and Path(d) != Path(sys.executable).parent]
    env["PATH"] = os.pathsep.join(parts or ["/usr/bin", "/bin"])
    beside = Path(exe).resolve().parent / "python3"
    if "CLOUDSDK_PYTHON" not in env and beside.exists():
        env["CLOUDSDK_PYTHON"] = str(beside)
    return env


def gcloud(*args: str, timeout: float = 60) -> str:
    exe = find_gcloud()
    if exe is None:
        raise RuntimeError("the gcloud CLI isn't installed (https://cloud.google.com/sdk/docs/install)")
    out = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, env=_gcloud_env(exe))
    if out.returncode != 0:
        raise RuntimeError((out.stderr or out.stdout).strip().splitlines()[-1] if (out.stderr or out.stdout).strip()
                           else f"gcloud {' '.join(args)} failed")
    return out.stdout.strip()


def gcloud_account() -> str | None:
    """The account the gcloud CLI is signed in as, or None."""
    try:
        account = gcloud("config", "get-value", "account", timeout=20)
    except (RuntimeError, OSError, subprocess.SubprocessError):
        return None
    return account if account and "@" in account else None


class _GcloudSession:
    """Requests with the gcloud CLI's own login (``gcloud auth login``): one sign-in for everything."""

    def __init__(self):
        import requests

        self.http = requests.Session()
        self._token: tuple[str, float] | None = None

    def _bearer(self, fresh: bool = False) -> str:
        if fresh or self._token is None or time.time() - self._token[1] > 40 * 60:
            self._token = (gcloud("auth", "print-access-token"), time.time())
        return self._token[0]

    def request(self, method: str, url: str, **kw):
        headers = dict(kw.pop("headers", None) or {})
        for attempt in (0, 1):
            headers["Authorization"] = f"Bearer {self._bearer(fresh=attempt == 1)}"
            r = self.http.request(method, url, headers=headers, **kw)
            if r.status_code != 401:
                return r
        return r

    def get(self, url: str, **kw):
        return self.request("GET", url, **kw)


class GcpRest:
    """Google Cloud REST calls with the user's gcloud CLI login (or, without gcloud, the application-default
    login). Only the engine uses it; agents and experiments never see these credentials."""

    def __init__(self, project: str, region: str):
        self.project, self.region = project, region
        if gcloud_account():
            self.session = _GcloudSession()
            return
        import google.auth
        from google.auth.transport.requests import AuthorizedSession

        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        if hasattr(creds, "with_quota_project") and project:
            creds = creds.with_quota_project(project)
        self.session = AuthorizedSession(creds)

    def call(self, method: str, url: str, *, ok404: bool = False, **kw) -> dict | None:
        r = self.session.request(method, url, timeout=120, **kw)
        if r.status_code == 404 and ok404:
            return None
        if r.status_code >= 400:
            try:
                message = r.json()["error"]["message"]
            except (ValueError, KeyError, TypeError):
                message = r.text[:500]
            raise GcpError(r.status_code, message)
        return r.json() if r.content and "json" in r.headers.get("content-type", "") else {}

    # storage
    def put(self, bucket: str, name: str, data: bytes) -> None:
        self.call("POST", f"https://storage.googleapis.com/upload/storage/v1/b/{bucket}/o",
                  params={"uploadType": "media", "name": name}, data=data,
                  headers={"Content-Type": "application/octet-stream"})

    def get(self, bucket: str, name: str) -> bytes | None:
        from urllib.parse import quote

        r = self.session.get(f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{quote(name, safe='')}",
                             params={"alt": "media"}, timeout=120)
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise GcpError(r.status_code, r.text[:500])
        return r.content

    def exists(self, bucket: str, name: str) -> bool:
        from urllib.parse import quote

        return self.call("GET", f"https://storage.googleapis.com/storage/v1/b/{bucket}/o/{quote(name, safe='')}",
                         ok404=True) is not None

    def list(self, bucket: str, prefix: str) -> list[str]:
        names, token = [], None
        while True:
            page = self.call("GET", f"https://storage.googleapis.com/storage/v1/b/{bucket}/o",
                             params={"prefix": prefix, **({"pageToken": token} if token else {})}) or {}
            names += [o["name"] for o in page.get("items", [])]
            token = page.get("nextPageToken")
            if not token:
                return names

    # batch
    def create_job(self, job_id: str, body: dict) -> str:
        parent = f"projects/{self.project}/locations/{self.region}"
        job = self.call("POST", f"https://batch.googleapis.com/v1/{parent}/jobs", params={"job_id": job_id}, json=body)
        return job["name"]

    def get_job(self, name: str) -> dict:
        return self.call("GET", f"https://batch.googleapis.com/v1/{name}") or {}

    def delete_job(self, name: str) -> None:
        self.call("DELETE", f"https://batch.googleapis.com/v1/{name}", ok404=True)


# ------------------------------------------------------------------ spending


class Spend:
    """Estimated cloud spend: finished jobs in a file, running ones in memory."""

    def __init__(self, home: Path):
        self.path = Path(home) / SPEND_FILE
        self.running: dict[str, tuple[float, float, int]] = {}  # job -> (started, price per hour, machines)

    def record(self, job: str, machine: Machine, seconds: float, tasks: int, project: str | None) -> float:
        cost = machine.price * (seconds + BOOT_SECONDS * tasks) / 3600
        entry = {"day": date.today().isoformat(), "at": datetime.now().isoformat(timespec="seconds"), "job": job,
                 "machine": machine.type, "tasks": tasks, "seconds": round(seconds, 1), "usd": round(cost, 4),
                 "project": project, "gpu_seconds": round(seconds * machine.gpus, 1)}
        with open(self.path, "a") as fh:
            fh.write(json.dumps(entry) + "\n")
        return cost

    def finished(self, day: str | None = None) -> list[dict]:
        day = day or date.today().isoformat()
        try:
            lines = self.path.read_text().splitlines()
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("day") == day:
                out.append(e)
        return out

    def running_usd(self) -> float:
        now = time.time()
        return sum(price * machines * (now - started + BOOT_SECONDS) / 3600
                   for started, price, machines in self.running.values())

    def today(self) -> float:
        return sum(e["usd"] for e in self.finished()) + self.running_usd()

    def gpu_hours(self) -> float:
        return round(sum(e.get("gpu_seconds", 0) for e in self.finished()) / 3600, 2)

    def by_project(self) -> dict[str, float]:
        totals: dict[str, float] = {}
        for e in self.finished():
            key = e.get("project") or "setup"
            totals[key] = totals.get(key, 0.0) + e["usd"]
        return totals


# ------------------------------------------------------------------ the backend


def _tar(folder: Path) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in sorted(folder.rglob("*")):
            rel = path.relative_to(folder)
            if rel.parts and rel.parts[0] in (".git", "__pycache__"):
                continue
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                continue
            tar.add(path, arcname=str(rel), recursive=False)
    return buf.getvalue()


@dataclass
class _Run:
    job: str
    name: str | None = None
    state: str = "QUEUED"
    machines: int = 0
    gpus: int = 0  # GPUs across the machines granted


class CloudBackend:
    """Runs seeds as Batch tasks. Waits (rather than failing) while the daily cap or machine limit is reached."""

    def __init__(self, home: Path | str, *, ops: Callable[[CloudSettings], CloudOps] | None = None,
                 poll: float = 15.0, wait: float = 60.0):
        self.home = Path(home).expanduser().resolve()
        self.runs_dir = self.home / "runs"
        self.spend = Spend(self.home)
        self._ops_factory = ops or (lambda s: GcpRest(s.project, s.region))
        self._ops: tuple[tuple[str, str], CloudOps] | None = None
        self.poll, self.wait = poll, wait
        self.machines_in_use = 0
        self.gpus_in_use = 0
        self.jobs: dict[str, _Run] = {}
        self.waiting: str | None = None  # why runs are waiting, for the app
        self._slots: asyncio.Condition | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def settings(self) -> CloudSettings:
        return CloudSettings.load(self.home)

    def ops(self, settings: CloudSettings) -> CloudOps:
        key = (settings.project, settings.region)
        if self._ops is None or self._ops[0] != key:
            self._ops = (key, self._ops_factory(settings))
        return self._ops[1]

    async def _call(self, fn, *args):
        try:
            return await asyncio.to_thread(fn, *args)
        except Exception as e:
            if isinstance(e, ComputeUnavailable):
                raise
            raise ComputeUnavailable(f"Google Cloud call failed: {e}") from e

    def status(self) -> dict:
        return {"spent_today_usd": round(self.spend.today(), 2), "machines_in_use": self.machines_in_use,
                "jobs": len(self.jobs), "waiting": self.waiting,
                # a list, not a map: project names are data, not keys the app's decoder would rename
                "by_project": [{"project": k, "usd": round(v, 2)} for k, v in sorted(self.spend.by_project().items())],
                "gpus_in_use": self.gpus_in_use, "gpu_hours_today": self.spend.gpu_hours()}

    # ---- limits

    def _bind(self) -> None:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            self._loop, self._slots = loop, asyncio.Condition()
            self._export_locks: dict[str, asyncio.Lock] = {}

    async def _reserve(self, want: int, machine: Machine) -> tuple[CloudSettings, int]:
        """Wait for machines under the limit and spend under the cap; return the settings and machines granted."""
        assert self._slots is not None
        async with self._slots:
            while True:
                s = self.settings()
                spent = self.spend.today()
                free = s.max_machines - self.machines_in_use
                if machine.gpus:
                    free = min(free, (s.max_gpus_total - self.gpus_in_use) // machine.gpus)
                if machine.gpus and machine.gpus > s.max_gpus_total:
                    raise ComputeUnavailable(f"this run needs {machine.gpus} GPU(s), more than the {s.max_gpus_total} "
                                             f"allowed at once in Settings")
                if spent >= s.daily_cap_usd:
                    self.waiting = (f"today's estimated cloud spend (${spent:.2f}) reached the daily cap "
                                    f"(${s.daily_cap_usd:.2f}); runs wait for tomorrow or a higher cap")
                elif free < 1:
                    self.waiting = (f"all {s.max_gpus_total} GPUs allowed at once are in use"
                                    if machine.gpus and self.machines_in_use < s.max_machines
                                    else f"all {s.max_machines} cloud machines are busy")
                else:
                    self.waiting = None
                    granted = min(want, free)
                    self.machines_in_use += granted
                    self.gpus_in_use += granted * machine.gpus
                    return s, granted
                log.info("cloud runs waiting: %s", self.waiting)
                try:
                    await asyncio.wait_for(self._slots.wait(), self.wait)
                except TimeoutError:
                    pass

    async def _release(self, n: int, gpus: int = 0) -> None:
        assert self._slots is not None
        async with self._slots:
            self.machines_in_use -= n
            self.gpus_in_use -= gpus
            self._slots.notify_all()

    def poke(self) -> None:
        """Settings changed: let waiting runs look again."""
        if self._slots is not None and self._loop is not None:
            async def wake():
                async with self._slots:
                    self._slots.notify_all()
            asyncio.run_coroutine_threadsafe(wake(), self._loop)

    # ---- running

    async def run(self, repo: Repo, spec: JobSpec) -> list[SeedOutcome]:
        self._bind()
        settings = self.settings()
        ops = self.ops(settings)
        src = self.runs_dir / spec.commit[:12] / "src"
        async with self._export_locks.setdefault(spec.commit, asyncio.Lock()):
            if not (src / MANIFEST).exists():
                tmp = src.with_name("src.partial")
                shutil.rmtree(tmp, ignore_errors=True)
                repo.export(spec.commit, tmp)
                tmp.rename(src)
            code = f"code/{spec.commit}.tar.gz"
            if not await self._call(ops.exists, settings.bucket, code):
                await self._call(ops.put, settings.bucket, code, _tar(src))
        try:
            manifest = json.loads((src / MANIFEST).read_text())
            entry = _python([str(x) for x in manifest["entrypoint"]])
            res = resources(manifest, settings)
            machine = machine_for(res)
        except (OSError, KeyError, ValueError) as e:
            return [SeedOutcome(s, False, error=f"bad {MANIFEST}: {e}") for s in spec.seeds]
        heldout_project = spec.project if spec.heldout_allowed else None
        if heldout_project and spec.heldout_dir:
            await self._sync_heldout(ops, settings, spec.project, Path(spec.heldout_dir))
        return await self._job(
            ops, list(spec.seeds), spec.splits, code=code, entry=entry, machine=machine, timeout_min=res.timeout_min,
            network=manifest.get("network", True) is not False, requirements=(src / "requirements.txt").is_file(),
            heldout_project=heldout_project, cache_project=spec.project,
            local=self.runs_dir / spec.commit[:12], tag=spec.commit[:8])

    async def smoke(self, tree: Path, config: str | None = None) -> tuple[bool, str]:
        """One seed of a working tree on the machine its manifest asks for."""
        self._bind()
        settings = self.settings()
        ops = self.ops(settings)
        work = Path(tempfile.mkdtemp(prefix="smoke-", dir=self.runs_dir if self.runs_dir.exists() else None))
        try:
            shutil.copytree(tree, work / "src", ignore=shutil.ignore_patterns(".git", "__pycache__"))
            if config:
                (work / "src" / RUN_POINTER).write_text(json.dumps({"config": config}) + "\n")
            try:
                manifest = json.loads((work / "src" / MANIFEST).read_text())
                entry = _python([str(x) for x in manifest["entrypoint"]] + [str(x) for x in manifest.get("smoke_args", [])])
                res = resources(manifest, settings)
                machine = machine_for(res)
            except (OSError, KeyError, ValueError) as e:
                return False, f"could not start: {e}"
            code = f"smoke/{secrets.token_hex(8)}.tar.gz"
            try:
                await self._call(ops.put, settings.bucket, code, _tar(work / "src"))
                [outcome] = await self._job(
                    ops, [0], ("val",), code=code, entry=entry, machine=machine, timeout_min=res.timeout_min,
                    network=manifest.get("network", True) is not False,
                    requirements=(work / "src" / "requirements.txt").is_file(), heldout_project=None,
                    cache_project=None, local=work, tag="smoke")
            except ComputeUnavailable as e:
                return False, (f"The platform couldn't run this check in the cloud, which is not a problem with the "
                               f"code: {e}")
            text = Path(outcome.log_path).read_text(errors="replace") if outcome.log_path else ""
            tail = "\n".join(text.strip().splitlines()[-30:])
            return outcome.ok, "" if outcome.ok else (tail or outcome.error or "")
        finally:
            shutil.rmtree(work, ignore_errors=True)

    async def _sync_heldout(self, ops: CloudOps, settings: CloudSettings, project: str, folder: Path) -> None:
        """Copy the project's held-back folder to the held-back bucket, once per change."""
        if not folder.is_dir():
            return
        files = sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink())
        stamp = json.dumps([[str(p.relative_to(folder)), p.stat().st_size, int(p.stat().st_mtime)] for p in files])
        marker = f"projects/{project}/STAMP"
        current = await self._call(ops.get, settings.heldout_bucket, marker)
        if current is not None and current.decode() == stamp:
            return
        for p in files:
            await self._call(ops.put, settings.heldout_bucket, f"projects/{project}/data/{p.relative_to(folder)}",
                             p.read_bytes())
        await self._call(ops.put, settings.heldout_bucket, marker, stamp.encode())

    async def _job(self, ops: CloudOps, seeds: list[int], splits: tuple[str, ...], *, code: str, entry: list[str],
                   machine: Machine, timeout_min: int, network: bool, requirements: bool, heldout_project: str | None,
                   cache_project: str | None, local: Path, tag: str) -> list[SeedOutcome]:
        settings, granted = await self._reserve(len(seeds), machine)
        job_id = f"pr-{re.sub(r'[^a-z0-9]', '', tag.lower())[:12]}-{secrets.token_hex(4)}"
        run = _Run(job_id, machines=granted, gpus=granted * machine.gpus)
        self.jobs[job_id] = run
        started = time.time()
        try:
            body = job_body(settings, job=job_id, code=code, seeds=seeds, splits=splits, entry=entry, machine=machine,
                            timeout_min=timeout_min, network=network, requirements=requirements,
                            heldout_project=heldout_project, cache_project=cache_project, parallelism=granted)
            run.name = await self._call(ops.create_job, job_id, body)
            log.info("cloud job %s: %d seed(s) on %s", job_id, len(seeds), machine.type)
            job = await self._wait(ops, run, settings)
            return await self._collect(ops, settings, job_id, job, seeds, splits, machine, local, cache_project)
        finally:
            self.spend.running.pop(job_id, None)
            if run.state not in TERMINAL and run.name:  # cancelled or failed while waiting: stop paying for it
                try:
                    await asyncio.to_thread(ops.delete_job, run.name)
                except Exception as e:  # best effort
                    log.warning("couldn't delete cloud job %s: %s", job_id, e)
            self.jobs.pop(job_id, None)
            await self._release(granted, granted * machine.gpus)
            log.debug("cloud job %s took %.0fs", job_id, time.time() - started)

    async def _wait(self, ops: CloudOps, run: _Run, settings: CloudSettings) -> dict:
        submitted = time.time()
        while True:
            job = await self._call(ops.get_job, run.name)
            run.state = (job.get("status") or {}).get("state", "QUEUED")
            if run.state == "RUNNING" and run.job not in self.spend.running:
                self.spend.running[run.job] = (time.time(), 0.0, 0)
            if run.job in self.spend.running:
                started = self.spend.running[run.job][0]
                self.spend.running[run.job] = (started, _price(job, settings), run.machines)
            if run.state in TERMINAL:
                return job
            if run.job not in self.spend.running and time.time() - submitted > settings.schedule_timeout_min * 60:
                raise ComputeUnavailable(f"no cloud machine started within {settings.schedule_timeout_min} minutes"
                                         f"{_events(job)}")
            await asyncio.sleep(self.poll)

    async def _collect(self, ops: CloudOps, settings: CloudSettings, job_id: str, job: dict, seeds: list[int],
                       splits: tuple[str, ...], machine: Machine, local: Path, project: str | None) -> list[SeedOutcome]:
        outcomes, seconds, missing = [], 0.0, []
        prefix = f"runs/{job_id}"
        for seed in seeds:
            base = f"{prefix}/seed{seed}"
            files = {name: await self._call(ops.get, settings.bucket, f"{base}/{name}")
                     for name in ("uploaded", "exit_code", "metrics.jsonl", "log.txt", "start", "end")}
            if files["uploaded"] is None:
                missing.append(seed)
                continue
            try:
                seconds += max(0.0, float(files["end"]) - float(files["start"]))
            except (TypeError, ValueError):
                pass
            out_dir = local / f"seed{seed}-{'+'.join(splits)}"
            out_dir.mkdir(parents=True, exist_ok=True)
            log_path = out_dir / "log.txt"
            log_path.write_bytes(files["log.txt"] or b"")
            code = (files["exit_code"] or b"").decode().strip()
            if code == "":
                outcomes.append(SeedOutcome(seed, False, error="timed out or was killed", log_path=str(log_path)))
                continue
            if code != "0":
                tail = (files["log.txt"] or b"").decode(errors="replace").strip().splitlines()[-1:] or [""]
                outcomes.append(SeedOutcome(seed, False, error=f"exit code {code}: {tail[0]}", log_path=str(log_path)))
                continue
            metrics_path = out_dir / "metrics.jsonl"
            metrics_path.write_bytes(files["metrics.jsonl"] or b"")
            try:
                outcomes.append(SeedOutcome(seed, True, parse_metrics(metrics_path, splits), log_path=str(log_path)))
            except (OSError, ValueError, KeyError) as e:
                outcomes.append(SeedOutcome(seed, False, error=f"could not read metrics: {e}", log_path=str(log_path)))
        tasks = len(seeds) - len(missing)
        if tasks:
            self.spend.record(job_id, machine, seconds, tasks, project)
        if missing:  # the machine never finished the task: a cloud problem, not the experiment's result
            raise ComputeUnavailable(f"cloud job {job_id} lost {len(missing)} of {len(seeds)} seed(s){_events(job)}")
        return outcomes


def _price(job: dict, settings: CloudSettings) -> float:
    try:
        mtype = job["allocationPolicy"]["instances"][0]["policy"]["machineType"]
    except (KeyError, IndexError, TypeError):
        return 0.0
    for m in CPU_MACHINES + [m for pool in GPU_MACHINES.values() for m in pool]:
        if m.type == mtype:
            return m.price
    return 0.0


def _events(job: dict) -> str:
    events = [e.get("description", "") for e in (job.get("status") or {}).get("statusEvents", [])][-2:]
    return f" ({'; '.join(e for e in events if e)})" if any(events) else ""


class RoutingBackend:
    """Sends runs to the cloud when cloud runs are on and set up, and to this Mac otherwise."""

    def __init__(self, local, cloud: CloudBackend):
        self.local, self.cloud = local, cloud

    def _pick(self):
        return self.cloud if self.cloud.settings().active else self.local

    def check_resources(self, raw: dict) -> str:
        """Validate a trial's machine request against the cloud settings; returns the machine, in words."""
        s = self.cloud.settings()
        if not s.active:
            raise ValueError("runs go on the user's Mac, which has no machine choice; leave out resources")
        res = resources({"resources": raw}, s)
        if res.gpu and res.gpu not in s.allowed_gpus:
            allowed = ", ".join(s.allowed_gpus) or "none"
            raise ValueError(f"{res.gpu} GPUs aren't allowed in this project's settings (allowed: {allowed})")
        if res.gpus > min(s.max_gpus, s.max_gpus_total):
            raise ValueError(f"a run may ask for at most {min(s.max_gpus, s.max_gpus_total)} GPU(s)")
        m = machine_for(res)
        if res.timeout_min > 24 * 60:
            raise ValueError("one run can take at most 24 hours (timeout_min 1440)")
        gpu = f", {m.gpus}x {res.gpu.upper()}" if res.gpu else ""
        return f"{m.type} ({m.cpus} CPUs, {m.memory_gb:g} GB{gpu}, about ${m.price:.2f}/hour)"

    def describe(self) -> str:
        """For the Design prompt: where runs go and how to ask for a machine."""
        s = self.cloud.settings()
        if not s.active:
            return ("   Runs go on the user's Mac, one CPU core per seed and no GPU, so keep each run small enough to "
                    "finish there.")
        most = min(s.max_gpus, s.max_gpus_total)
        gpus = "; ".join(f"{k}: {', '.join(str(g) for g in sorted({m.gpus for m in v}) if g <= most)}"
                         for k, v in GPU_MACHINES.items() if k in s.allowed_gpus and most >= 1) or "none (GPUs are turned off)"
        return (f"   Runs go to Google Cloud, one machine per seed. By default each gets {s.cpus} CPUs, {s.memory_gb} GB and "
                f"{s.timeout_min} minutes. If the test needs more (a bigger model, a GPU, a longer search), pass "
                f"`resources` when you call lock_preregistration, e.g. "
                f"{{\"cpus\": 8, \"memory_gb\": 32, \"gpu\": \"l4\", \"gpus\": 1, \"timeout_min\": 240}}. GPU types and "
                f"counts you may ask for: {gpus}. Ask for what the test needs and no more: machines cost money, an L4 is "
                f"cheapest, and an H100 costs about 15 times as much. The smoke test runs on the same machine. Code that runs on a "
                f"GPU should fall back to CPU (torch.cuda.is_available()), because the baseline may run without one.")

    async def run(self, repo: Repo, spec: JobSpec) -> list[SeedOutcome]:
        return await self._pick().run(repo, spec)

    async def smoke(self, tree: Path, config: str | None = None) -> tuple[bool, str]:
        return await self._pick().smoke(tree, config=config)
