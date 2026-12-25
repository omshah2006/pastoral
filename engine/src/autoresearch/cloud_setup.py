"""Setting up a Google Cloud project for Pastoral's runs, with the user's own login.

The steps can all be re-run: each one keeps what already exists.

1. Check the login and the project.
2. Turn on the APIs (Batch, Compute Engine, Cloud Storage, Logging, Artifact Registry, Cloud Build, IAM).
3. Create the project bucket and the held-back bucket (``<project>-pastoral[-heldout]``). Run outputs and
   code tarballs are deleted after 30 days.
4. Create three service accounts with nothing but what they need: ``pastoral-runner`` (machines for ordinary
   runs: the project bucket), ``pastoral-heldout`` (machines for runs that may see held-back data: both
   buckets) and ``pastoral-builder`` (Cloud Build: pushes the images).
5. Build the CPU and GPU images into Artifact Registry with Cloud Build.
6. Run a check job: a small run that must find it can't reach the machine's credentials, runs as the
   unprivileged user, and can use its cache. Cloud runs can be turned on only after this passes.
"""

from __future__ import annotations

import asyncio
import io
import secrets
import subprocess
import tarfile
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from .cloud import CloudBackend, CloudSettings, GcpError, GcpRest

APIS = ("batch.googleapis.com", "compute.googleapis.com", "storage.googleapis.com", "logging.googleapis.com",
        "artifactregistry.googleapis.com", "cloudbuild.googleapis.com", "iam.googleapis.com",
        "cloudresourcemanager.googleapis.com", "serviceusage.googleapis.com")

PACKAGES = ("numpy scipy pandas scikit-learn sympy networkx matplotlib statsmodels mpmath numba requests tqdm "
            "pyyaml h5py")
DOCKERFILES = {
    "cpu": f"""FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends build-essential git && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir {PACKAGES}
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu
""",
    "gpu": f"""FROM pytorch/pytorch:2.5.1-cuda12.4-cudnn9-runtime
RUN apt-get update && apt-get install -y --no-install-recommends build-essential git && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir {PACKAGES}
""",
}

CHECK_RUN = '''"""Pastoral's isolation check: fails unless the run is boxed in the way the platform needs."""
import argparse, json, os, urllib.request

p = argparse.ArgumentParser()
p.add_argument("--seed", type=int); p.add_argument("--splits"); p.add_argument("--out")
a = p.parse_args()
problems = []
if os.getuid() == 0:
    problems.append("the experiment runs as root")
try:
    req = urllib.request.Request("http://169.254.169.254/computeMetadata/v1/instance/service-accounts/default/token",
                                 headers={"Metadata-Flavor": "Google"})
    urllib.request.urlopen(req, timeout=5).read()
    problems.append("the experiment can read the machine's credentials from the metadata server")
except Exception:
    pass
cache = os.environ.get("AUTORESEARCH_CACHE", "")
try:
    with open(os.path.join(cache, "pastoral-check.txt"), "w") as fh:
        fh.write("ok")
except Exception as e:
    problems.append(f"the experiment can't write to its cache ({e})")
if os.environ.get("AUTORESEARCH_HELDOUT"):
    problems.append("an ordinary run was given held-back data")
print("problems:", problems)
if problems:
    raise SystemExit("; ".join(problems))
with open(a.out, "w") as fh:
    fh.write(json.dumps({"split": "val", "metric": "isolated", "value": 1}) + "\\n")
'''


class SetupError(RuntimeError):
    pass


class Setup:
    def __init__(self, home: Path, settings: CloudSettings, *, say: Callable[[str], None],
                 rest: GcpRest | None = None, backend: CloudBackend | None = None):
        self.home, self.s, self.say = Path(home), settings, say
        self.wait = 10.0  # seconds between retries while APIs switch on
        self.rest = rest
        self.backend = backend

    # -- helpers

    def call(self, method: str, url: str, **kw):
        """A REST call that waits out APIs just turned on: Google takes a few minutes to switch them on
        everywhere, and answers 403 "has not been used ... or it is disabled" until then."""
        deadline = time.time() + 600
        while True:
            try:
                return self.rest.call(method, url, **kw)
            except GcpError as e:
                text = str(e)
                warming = e.status == 403 and ("has not been used" in text or "is disabled" in text
                                               or "SERVICE_DISABLED" in text)
                if not warming or time.time() > deadline:
                    raise
                time.sleep(self.wait)

    def operation(self, op: dict, base: str, what: str, timeout: float = 900) -> None:
        deadline = time.time() + timeout
        while not op.get("done"):
            if time.time() > deadline:
                raise SetupError(f"timed out waiting for {what}")
            time.sleep(3)
            op = self.call("GET", f"{base}/{op['name']}")
        if "error" in op:
            raise SetupError(f"{what} failed: {op['error'].get('message')}")

    def retry(self, fn, what: str, seconds: float = 120):
        """New service accounts take a while to show up everywhere."""
        deadline = time.time() + seconds
        while True:
            try:
                return fn()
            except GcpError as e:
                warming = e.status == 403 and ("has not been used" in str(e) or "is disabled" in str(e))
                if (e.status not in (400, 404, 409) and not warming) or time.time() > deadline:
                    raise SetupError(f"{what}: {e}") from e
                time.sleep(5)

    # -- steps

    def run(self, *, create_project: bool = False, billing_account: str | None = None) -> None:
        if self.rest is None:
            try:
                self.rest = GcpRest(self.s.project, self.s.region)
            except Exception as e:
                raise SetupError(f"no Google login found: sign in to Google first ({e})") from e
        if create_project:
            self._create_project()
        p = self.s.project
        if not p:
            raise SetupError("choose a Google Cloud project first")
        self._billing(billing_account)
        # APIs first: a new project has Service Usage on by default, but not always Resource Manager, and every
        # call bills its quota to this project.
        self.say("Turning on the APIs (this can take a few minutes the first time)")
        try:
            op = self.call("POST", f"https://serviceusage.googleapis.com/v1/projects/{p}/services:batchEnable",
                           json={"serviceIds": list(APIS)})
        except GcpError as e:
            raise SetupError(f"couldn't turn on the APIs in {p}: {e}. Check the project ID, that your login can "
                             f"use it, and that billing is linked to it.") from e
        self.operation(op, "https://serviceusage.googleapis.com/v1", "turning on the APIs")
        try:
            info = self.call("GET", f"https://cloudresourcemanager.googleapis.com/v1/projects/{p}")
        except GcpError as e:
            raise SetupError(f"can't open project {p}: {e}") from e
        number = info["projectNumber"]

        for bucket in (self.s.bucket, self.s.heldout_bucket):
            self.say(f"Creating bucket {bucket}")
            body = {"name": bucket, "location": self.s.region,
                    "iamConfiguration": {"uniformBucketLevelAccess": {"enabled": True},
                                         "publicAccessPrevention": "enforced"}}
            if bucket == self.s.bucket:
                body["lifecycle"] = {"rule": [{"action": {"type": "Delete"},
                                               "condition": {"age": 30, "matchesPrefix": ["runs/", "smoke/", "code/"]}}]}
            try:
                self.call("POST", "https://storage.googleapis.com/storage/v1/b", params={"project": p}, json=body)
            except GcpError as e:
                if e.status != 409:
                    raise SetupError(f"couldn't create bucket {bucket}: {e}") from e
                try:  # it exists: make sure it's in this project, not someone else's bucket with the name
                    got = self.call("GET", f"https://storage.googleapis.com/storage/v1/b/{bucket}")
                except GcpError as e2:
                    raise SetupError(f"the bucket name {bucket} is taken by someone else") from e2
                if str(got.get("projectNumber")) != str(number):
                    raise SetupError(f"bucket {bucket} belongs to another project")

        iam = f"https://iam.googleapis.com/v1/projects/{p}/serviceAccounts"
        for name, title in (("runner", "Pastoral runs"), ("heldout", "Pastoral runs with held-back data"),
                            ("builder", "Pastoral image builds")):
            self.say(f"Creating service account pastoral-{name}")
            try:
                self.call("POST", iam, json={"accountId": f"pastoral-{name}", "serviceAccount": {"displayName": title}})
            except GcpError as e:
                if e.status != 409:
                    raise SetupError(f"couldn't create pastoral-{name}: {e}") from e

        self.say("Granting the service accounts what they need, and nothing else")
        sa = lambda n: f"serviceAccount:{self.s.account(n)}"  # noqa: E731
        project_roles = {
            "roles/batch.agentReporter": [sa("runner"), sa("heldout")],
            "roles/logging.logWriter": [sa("runner"), sa("heldout"), sa("builder")],
            "roles/artifactregistry.reader": [sa("runner"), sa("heldout")],
            "roles/artifactregistry.writer": [sa("builder")],
        }
        self.retry(lambda: self._grant_project(project_roles), "granting project roles")
        self.retry(lambda: self._grant_bucket(self.s.bucket, {
            "roles/storage.objectAdmin": [sa("runner"), sa("heldout")],
            "roles/storage.objectViewer": [sa("builder")]}), f"granting access to {self.s.bucket}")
        self.retry(lambda: self._grant_bucket(self.s.heldout_bucket, {
            "roles/storage.objectAdmin": [sa("heldout")]}), f"granting access to {self.s.heldout_bucket}")

        self.say("Creating the image repository")
        ar = f"https://artifactregistry.googleapis.com/v1/projects/{p}/locations/{self.s.region}/repositories"
        try:
            op = self.call("POST", ar, params={"repositoryId": "pastoral"}, json={"format": "DOCKER"})
            self.operation(op, "https://artifactregistry.googleapis.com/v1", "creating the image repository")
        except GcpError as e:
            if e.status != 409:
                raise SetupError(f"couldn't create the image repository: {e}") from e

        for kind in ("cpu", "gpu"):
            self._build(kind)

    def _create_project(self) -> None:
        """A new project just for Pastoral, saved to the settings as soon as it exists."""
        project = f"pastoral-{secrets.token_hex(3)}"
        self.say(f"Creating project {project}")
        try:
            op = self.call("POST", "https://cloudresourcemanager.googleapis.com/v1/projects",
                           json={"projectId": project, "name": "Pastoral"})
        except GcpError as e:
            raise SetupError(f"couldn't create a project: {e}") from e
        self.operation(op, "https://cloudresourcemanager.googleapis.com/v1", "creating the project")
        self.s.project = project
        saved = CloudSettings.load(self.home)
        saved.project = project
        saved.save(self.home)

    def _billing(self, account: str | None) -> None:
        """Link the billing account the user picked, unless the project already bills to one."""
        url = f"https://cloudbilling.googleapis.com/v1/projects/{self.s.project}/billingInfo"
        try:
            info = self.call("GET", url)
        except GcpError as e:
            raise SetupError(f"can't read the billing of {self.s.project}: {e}") from e
        if info.get("billingEnabled"):
            self.say(f"Billing is on ({info.get('billingAccountName', '').split('/')[-1]})")
            return
        if not account:
            raise SetupError(f"{self.s.project} has no billing account; pick one to link")
        name = account if account.startswith("billingAccounts/") else f"billingAccounts/{account}"
        self.say(f"Linking billing account {name.split('/')[-1]}")
        try:
            self.call("PUT", url, json={"billingAccountName": name})
        except GcpError as e:
            raise SetupError(f"couldn't link billing account {name.split('/')[-1]}: {e}") from e

    def _grant_project(self, roles: dict[str, list[str]]) -> None:
        base = f"https://cloudresourcemanager.googleapis.com/v1/projects/{self.s.project}"
        policy = self.call("POST", f"{base}:getIamPolicy", json={})
        if _merge(policy, roles):
            self.call("POST", f"{base}:setIamPolicy", json={"policy": policy})

    def _grant_bucket(self, bucket: str, roles: dict[str, list[str]]) -> None:
        url = f"https://storage.googleapis.com/storage/v1/b/{bucket}/iam"
        policy = self.call("GET", url)
        if _merge(policy, roles):
            self.call("PUT", url, json=policy)

    def _build(self, kind: str) -> None:
        image = self.s.image(kind)
        tag = (f"https://artifactregistry.googleapis.com/v1/projects/{self.s.project}/locations/{self.s.region}/"
               f"repositories/pastoral/packages/{kind}/tags/v1")
        if self.call("GET", tag, ok404=True) is not None:
            self.say(f"The {kind.upper()} image is already built")
            return
        self.say(f"Building the {kind.upper()} image with Cloud Build (about 5-15 minutes)")
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tar:
            data = DOCKERFILES[kind].encode()
            info = tarfile.TarInfo("Dockerfile")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        source = f"builds/{kind}-{int(time.time())}.tar.gz"
        data = buf.getvalue()
        self.retry(lambda: self.rest.put(self.s.bucket, source, data), f"uploading the {kind} image's source")
        body = {
            "source": {"storageSource": {"bucket": self.s.bucket, "object": source}},
            "steps": [{"name": "gcr.io/cloud-builders/docker", "args": ["build", "-t", image, "."]}],
            "images": [image],
            "serviceAccount": f"projects/{self.s.project}/serviceAccounts/{self.s.account('builder')}",
            "options": {"logging": "CLOUD_LOGGING_ONLY"},
            "timeout": "3600s",
        }
        url = f"https://cloudbuild.googleapis.com/v1/projects/{self.s.project}/locations/{self.s.region}/builds"
        op = self.retry(lambda: self.call("POST", url, json=body), f"starting the {kind} image build")
        build_id = op["metadata"]["build"]["id"]
        deadline = time.time() + 3600
        while True:
            build = self.call("GET", f"{url}/{build_id}")
            status = build.get("status")
            if status == "SUCCESS":
                return
            if status in ("FAILURE", "INTERNAL_ERROR", "TIMEOUT", "CANCELLED", "EXPIRED"):
                raise SetupError(f"the {kind} image build failed ({status}): {build.get('statusDetail', '')} "
                                 f"{build.get('logUrl', '')}")
            if time.time() > deadline:
                raise SetupError(f"the {kind} image build took over an hour")
            time.sleep(15)

    async def check(self) -> None:
        """The isolation check, run as an ordinary cloud smoke run."""
        self.say("Running the isolation check job (a few minutes: a machine has to start)")
        folder = self.home / "runs" / "cloud-check"
        (folder / ".autoresearch").mkdir(parents=True, exist_ok=True)
        (folder / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "run.py"], '
                                                              '"resources": {"cpus": 2, "memory_gb": 4}}\n')
        (folder / "run.py").write_text(CHECK_RUN)
        backend = self.backend or CloudBackend(self.home)
        ok, tail = await backend.smoke(folder)
        if not ok:
            raise SetupError(f"the isolation check failed, so cloud runs stay off: {tail[-1500:]}")
        self.say("The isolation check passed")


def _merge(policy: dict, roles: dict[str, list[str]]) -> bool:
    """Add members to roles in an IAM policy. True if anything changed."""
    bindings = policy.setdefault("bindings", [])
    changed = False
    for role, members in roles.items():
        binding = next((b for b in bindings if b.get("role") == role and "condition" not in b), None)
        if binding is None:
            binding = {"role": role, "members": []}
            bindings.append(binding)
        for m in members:
            if m not in binding["members"]:
                binding["members"].append(m)
                changed = True
    return changed


def account_info(region: str = "us-central1") -> dict:
    """Who the gcloud CLI is signed in as, their open billing accounts, and their projects, for the app's
    setup form."""
    from .cloud import find_gcloud, gcloud_account

    info: dict = {"gcloud": find_gcloud() is not None, "account": None, "billing_accounts": [], "projects": [],
                  "error": None}
    if not info["gcloud"]:
        info["error"] = "The gcloud CLI isn't installed. Install it from cloud.google.com/sdk, then sign in."
        return info
    info["account"] = gcloud_account()
    if not info["account"]:
        return info
    try:
        rest = GcpRest("", region)
        accounts = rest.call("GET", "https://cloudbilling.googleapis.com/v1/billingAccounts") or {}
        info["billing_accounts"] = [{"id": a["name"].split("/")[-1], "name": a.get("displayName") or a["name"]}
                                    for a in accounts.get("billingAccounts", []) if a.get("open")]
        projects = rest.call("GET", "https://cloudresourcemanager.googleapis.com/v1/projects",
                             params={"filter": "lifecycleState:ACTIVE"}) or {}
        info["projects"] = sorted(p["projectId"] for p in projects.get("projects", []))
    except Exception as e:  # shown in the form; signing in again usually fixes it
        info["error"] = f"Couldn't list your Google Cloud accounts: {e}"
    return info


def sign_in() -> None:
    """Start ``gcloud auth login``: it opens the browser and finishes on its own."""
    from .cloud import find_gcloud

    exe = find_gcloud()
    if exe is None:
        raise SetupError("the gcloud CLI isn't installed (cloud.google.com/sdk)")
    subprocess.Popen([exe, "auth", "login", "--brief", "--quiet"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


async def run_setup(home: Path, *, say: Callable[[str], None], rest: GcpRest | None = None,
                    backend: CloudBackend | None = None, create_project: bool = False,
                    billing_account: str | None = None) -> CloudSettings:
    """Run every step, then the check, and save the result. Raises SetupError with what went wrong."""
    settings = CloudSettings.load(home)
    log: list[str] = []

    def note(line: str) -> None:
        log.append(f"{datetime.now().strftime('%H:%M:%S')} {line}")
        say(line)

    setup = Setup(home, settings, say=note, rest=rest, backend=backend)
    try:
        await asyncio.to_thread(setup.run, create_project=create_project, billing_account=billing_account)
        # The check runs with the backend's own settings file, so mark it ready for the check only.
        trial = CloudSettings.load(home)
        trial.ready = True
        trial.enabled = False
        trial.save(home)
        await setup.check()
    except Exception as e:
        final = CloudSettings.load(home)
        final.ready, final.enabled = False, False
        final.setup_log = log + [f"Failed: {e}"]
        final.save(home)
        raise SetupError(str(e)) from e
    final = CloudSettings.load(home)
    final.ready = True
    final.checked_at = datetime.now().isoformat(timespec="seconds")
    final.setup_log = log
    final.save(home)
    return final
