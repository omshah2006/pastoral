"""Cloud runs, with a fake Google Cloud that runs each task's generated commands in a temporary folder."""

import asyncio
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from autoresearch import cloud
from autoresearch.agents import ScriptedAgent, ScriptedHypothesis, ScriptedQuestion
from autoresearch.cloud import CloudBackend, CloudSettings, RoutingBackend, job_body, machine_for, resources
from autoresearch.contract import Contract, Metric
from autoresearch.engine import Engine
from autoresearch.gitrepo import Repo
from autoresearch.jobs import ComputeUnavailable, FunctionBackend, JobSpec, LocalBackend
from autoresearch.models import Status

RUN = '''import argparse, json, sys
p = argparse.ArgumentParser()
p.add_argument("--seed", type=int); p.add_argument("--splits"); p.add_argument("--out")
a = p.parse_args()
cfg = json.load(open("config.json"))
if cfg.get("crash"):
    sys.exit("boom")
with open(a.out, "w") as fh:
    for split in a.splits.split(","):
        fh.write(json.dumps({"split": split, "metric": "loss", "value": 1.0 - cfg["a"] + a.seed * 1e-4}) + "\\n")
print("ran seed", a.seed)
'''


class FakeCloud:
    """Stores objects in memory and runs a job's tasks when it is first polled."""

    def __init__(self, root: Path, *, lose: set[int] = frozenset(), fail_create: str | None = None):
        self.root, self.lose, self.fail_create = root, set(lose), fail_create
        self.objects: dict[tuple[str, str], bytes] = {}
        self.jobs: dict[str, dict] = {}
        self.bodies: list[dict] = []
        self.deleted: list[str] = []
        bin_dir = root / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        (bin_dir / "python").unlink(missing_ok=True)
        (bin_dir / "python").symlink_to(sys.executable)
        self.path = f"{bin_dir}:{os.environ['PATH']}"

    def put(self, bucket, name, data):
        self.objects[(bucket, name)] = bytes(data)

    def get(self, bucket, name):
        return self.objects.get((bucket, name))

    def exists(self, bucket, name):
        return (bucket, name) in self.objects

    def list(self, bucket, prefix):
        return [n for (b, n) in self.objects if b == bucket and n.startswith(prefix)]

    def create_job(self, job_id, body):
        if self.fail_create:
            raise cloud.GcpError(403, self.fail_create)
        self.bodies.append(body)
        name = f"projects/p/locations/r/jobs/{job_id}"
        self.jobs[name] = {"id": job_id, "body": body, "state": "QUEUED"}
        return name

    def get_job(self, name):
        job = self.jobs[name]
        if job["state"] == "QUEUED":
            job["state"] = "RUNNING"
        elif job["state"] == "RUNNING":
            self._execute(job)
            job["state"] = "SUCCEEDED"
        return {"status": {"state": job["state"], "statusEvents": [{"description": "fake event"}]},
                "allocationPolicy": job["body"]["allocationPolicy"]}

    def delete_job(self, name):
        self.deleted.append(name)

    def _execute(self, job):
        body = job["body"]
        group = body["taskGroups"][0]
        spec = group["taskSpec"]
        prepare = spec["runnables"][0]["script"]["text"]
        seeds = [int(x) for x in prepare.split("SEEDS=(")[1].split(")")[0].split()]
        code = prepare.split("tar -xzf /mnt/disks/main/")[1].split()[0]
        bucket = spec["volumes"][0]["gcs"]["remotePath"].rstrip("/")
        for index, seed in enumerate(seeds):
            if seed in self.lose:
                continue
            work = self.root / job["id"] / f"t{index}"
            (work / "src").mkdir(parents=True)
            for d in ("out", "tmp", "deps", "cache"):
                (work / d).mkdir()
            (work / "seed").write_text(f"{seed}\n")
            with tarfile.open(fileobj=io.BytesIO(self.objects[(bucket, code)])) as tar:
                tar.extractall(work / "src", filter="data")
            for r in spec["runnables"][1:]:
                if "container" not in r:
                    continue
                c = r["container"]
                assert c["volumes"] == [f"{cloud.WORK}:/work", "/mnt/disks/cache:/cache"]
                assert "--user 1000:1000" in c["options"]
                env = {k: v.replace("/cache", str(work / "cache")).replace("/work", str(work))
                       for k, v in r["environment"]["variables"].items()}
                command = c["commands"][1].replace("/work", str(work))
                subprocess.run(["/bin/sh", "-c", command], cwd=work / "src", env=env | {"PATH": self.path},
                               timeout=60)
            out = f"runs/{job['id']}/seed{seed}"
            for f in ("metrics.jsonl", "exit_code", "log.txt"):
                if (work / "out" / f).exists():
                    self.objects[(bucket, f"{out}/{f}")] = (work / "out" / f).read_bytes()
            self.objects[(bucket, f"{out}/start")] = b"1000\n"
            self.objects[(bucket, f"{out}/end")] = b"1060\n"
            self.objects[(bucket, f"{out}/uploaded")] = b""


def ready_settings(home: Path, **kw) -> CloudSettings:
    s = CloudSettings(enabled=True, project="pastoral-test", ready=True, **kw)
    home.mkdir(parents=True, exist_ok=True)
    s.save(home)
    return s


@pytest.fixture
def project(tmp_path):
    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["/usr/local/bin/python3.12", "run.py"]}')
    (src / "run.py").write_text(RUN)
    (src / "config.json").write_text('{"a": 0, "crash": 0}\n')
    return Repo.create(tmp_path / "repo", src)


def backend_for(tmp_path, fake, **kw):
    home = tmp_path / "home"
    ready_settings(home, **kw)
    return CloudBackend(home, ops=lambda s: fake, poll=0, wait=0.05)


# ------------------------------------------------------------------ machines and job bodies


def test_machine_choice():
    s = CloudSettings()
    assert machine_for(resources({}, s)).type == "n2-standard-4"
    assert machine_for(resources({"resources": {"cpus": 8, "memory_gb": 60}}, s)).type == "n2-highmem-8"
    assert machine_for(resources({"resources": {"gpu": "l4"}}, s)).type == "g2-standard-4"
    assert machine_for(resources({"resources": {"gpu": "a100", "gpus": 2}}, s)).type == "a2-highgpu-2g"
    with pytest.raises(ValueError, match="GPU counts: 1, 2, 4, 8"):
        machine_for(resources({"resources": {"gpu": "h100", "gpus": 3}}, s))
    with pytest.raises(ValueError, match="unknown gpu"):
        resources({"resources": {"gpu": "tpu"}}, s)


def test_job_body_isolation():
    s = CloudSettings(project="pastoral-test")
    common = dict(job="j", code="code/x.tar.gz", seeds=[3, 4], splits=("val",), entry=["python", "run.py"],
                  timeout_min=10, parallelism=2, cache_project="proj")
    plain = job_body(s, machine=machine_for(resources({}, s)), network=False, requirements=True,
                     heldout_project=None, **common)
    spec = plain["taskGroups"][0]["taskSpec"]
    assert plain["allocationPolicy"]["serviceAccount"]["email"].startswith("pastoral-runner@")
    assert plain["allocationPolicy"]["instances"][0]["policy"]["provisioningModel"] == "SPOT"
    assert [v["mountPath"] for v in spec["volumes"]] == ["/mnt/disks/main", "/mnt/disks/cache"]
    assert spec["volumes"][1]["gcs"]["remotePath"] == "pastoral-test-pastoral/cache/proj/open"
    assert not any(v["gcs"]["remotePath"].endswith("/") for v in spec["volumes"])  # Batch refuses a trailing slash
    containers = [r for r in spec["runnables"] if "container" in r]
    assert len(containers) == 2  # pip install, then the experiment
    assert containers[-1]["container"]["blockExternalNetwork"] is True
    assert "AUTORESEARCH_HELDOUT" not in containers[-1]["environment"]["variables"]
    assert spec["runnables"][-1]["alwaysRun"] is True
    assert "169.254.169.254" in spec["runnables"][0]["script"]["text"]

    gpu = machine_for(resources({"resources": {"gpu": "l4"}}, s))
    held = job_body(s, machine=gpu, network=True, requirements=False, heldout_project="proj", **common)
    spec = held["taskGroups"][0]["taskSpec"]
    assert held["allocationPolicy"]["serviceAccount"]["email"].startswith("pastoral-heldout@")
    assert held["allocationPolicy"]["instances"][0]["installGpuDrivers"] is True
    assert "/mnt/disks/heldout" in [v["mountPath"] for v in spec["volumes"]]
    assert spec["volumes"][1]["gcs"]["remotePath"] == "pastoral-test-pastoral-heldout/cache/proj"
    experiment = [r for r in spec["runnables"] if "container" in r][-1]
    assert experiment["environment"]["variables"]["AUTORESEARCH_HELDOUT"] == "/work/heldout"
    assert "--gpus all" in experiment["container"]["options"]
    assert experiment["container"]["imageUri"].endswith("/pastoral/gpu:v1")


def test_settings_validation(tmp_path):
    current = CloudSettings(project="pastoral-test", ready=True)
    with pytest.raises(ValueError, match="project ID"):
        cloud.validate({"project": "Bad_Name"}, current)
    moved = cloud.validate({"region": "europe-west4"}, current)
    assert moved.ready is False  # a new region needs setup again
    with pytest.raises(ValueError, match="run setup"):
        cloud.validate({"enabled": True, "region": "europe-west4"}, current)
    assert cloud.validate({"enabled": True, "ready": False}, current).ready is True  # the app can't fake setup


# ------------------------------------------------------------------ running


def test_runs_seeds_as_tasks(tmp_path, project):
    fake = FakeCloud(tmp_path / "cloud")
    backend = backend_for(tmp_path, fake)
    commit = project.rev("main")
    outcomes = asyncio.run(backend.run(project, JobSpec(commit, (0, 1, 2), ("val",), project="proj")))
    assert [o.ok for o in outcomes] == [True, True, True]
    assert outcomes[2].metrics["val"]["loss"] == pytest.approx(1.0002)
    assert "ran seed 2" in Path(outcomes[2].log_path).read_text()
    [body] = fake.bodies
    assert body["taskGroups"][0]["taskCount"] == "3"
    assert ("pastoral-test-pastoral", f"code/{commit}.tar.gz") in fake.objects
    assert backend.machines_in_use == 0 and backend.jobs == {}
    [spent] = backend.spend.finished()
    assert spent["tasks"] == 3 and spent["project"] == "proj" and spent["usd"] > 0
    # The Mac's interpreter path in the manifest became the image's python.
    assert "python run.py --splits val" in body["taskGroups"][0]["taskSpec"]["runnables"][-2]["container"]["commands"][1]


def test_experiment_failure_is_a_result(tmp_path, project):
    wt = tmp_path / "wt"
    project.create_branch("crash", project.rev("main"))
    project.add_worktree(wt, "crash")
    (wt / "config.json").write_text('{"a": 0, "crash": 1}\n')
    commit = project.commit_paths(wt, "crash", ["config.json"])
    backend = backend_for(tmp_path, FakeCloud(tmp_path / "cloud"))
    [o] = asyncio.run(backend.run(project, JobSpec(commit, (0,), ("val",))))
    assert not o.ok and o.error.startswith("exit code 1") and "boom" in o.error


def test_lost_task_is_not_a_result(tmp_path, project):
    backend = backend_for(tmp_path, FakeCloud(tmp_path / "cloud", lose={1}))
    with pytest.raises(ComputeUnavailable, match="lost 1 of 2"):
        asyncio.run(backend.run(project, JobSpec(project.rev("main"), (0, 1), ("val",))))
    assert backend.machines_in_use == 0


def test_cloud_errors_become_compute_unavailable(tmp_path, project):
    backend = backend_for(tmp_path, FakeCloud(tmp_path / "cloud", fail_create="quota exceeded for GPUS"))
    with pytest.raises(ComputeUnavailable, match="quota exceeded"):
        asyncio.run(backend.run(project, JobSpec(project.rev("main"), (0,), ("val",))))


def test_machine_limit_splits_parallelism(tmp_path, project):
    fake = FakeCloud(tmp_path / "cloud")
    backend = backend_for(tmp_path, fake, max_machines=2)
    asyncio.run(backend.run(project, JobSpec(project.rev("main"), (0, 1, 2, 3, 4), ("val",))))
    assert fake.bodies[0]["taskGroups"][0]["parallelism"] == "2"


def test_daily_cap_waits_until_raised(tmp_path, project):
    fake = FakeCloud(tmp_path / "cloud")
    backend = backend_for(tmp_path, fake, daily_cap_usd=0.0)

    async def go():
        task = asyncio.create_task(backend.run(project, JobSpec(project.rev("main"), (0,), ("val",))))
        await asyncio.sleep(0.2)
        assert not task.done() and "daily cap" in backend.waiting and fake.bodies == []
        s = CloudSettings.load(backend.home)
        s.daily_cap_usd = 5.0
        s.save(backend.home)
        backend.poke()
        return await asyncio.wait_for(task, 5)

    [o] = asyncio.run(go())
    assert o.ok and backend.waiting is None


def test_smoke_runs_in_the_cloud(tmp_path, project):
    fake = FakeCloud(tmp_path / "cloud")
    backend = backend_for(tmp_path, fake)
    wt = tmp_path / "smoke-wt"
    project.create_branch("smoke", project.rev("main"))
    project.add_worktree(wt, "smoke")
    assert asyncio.run(backend.smoke(wt)) == (True, "")
    (wt / "config.json").write_text('{"a": 0, "crash": 1}\n')
    ok, tail = asyncio.run(backend.smoke(wt))
    assert not ok and "boom" in tail
    assert not any(n.startswith("code/") for (_, n) in fake.objects)  # smoke code goes under smoke/


def test_routing_and_machine_requests(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    routing = RoutingBackend(LocalBackend(home / "runs"), CloudBackend(home))
    assert routing._pick() is routing.local
    assert "user's Mac" in routing.describe()
    with pytest.raises(ValueError, match="user's Mac"):
        routing.check_resources({"gpu": "l4"})
    ready_settings(home)
    assert routing._pick() is routing.cloud
    assert "Google Cloud" in routing.describe() and "h100" in routing.describe()
    assert routing.check_resources({"gpu": "l4"}).startswith("g2-standard-4")
    with pytest.raises(ValueError, match="24 hours"):
        routing.check_resources({"timeout_min": 5000})


# ------------------------------------------------------------------ the engine


CONTRACT = Contract(metrics=(Metric("loss", "min", 0.02),), discovery_seeds=3, max_seeds=10)


def test_engine_runs_in_the_cloud_with_a_gpu_request(tmp_path, project):
    baseline = tmp_path / "baseline"
    fake = FakeCloud(tmp_path / "cloud")
    home = tmp_path / "home2"
    ready_settings(home)
    routing = RoutingBackend(LocalBackend(home / "runs"), CloudBackend(home, ops=lambda s: fake, poll=0))

    def edit(wt):
        (wt / "config.json").write_text('{"a": 0.5, "crash": 0}\n')

    agent = ScriptedAgent([ScriptedQuestion("What lowers loss?", [
        ScriptedHypothesis("Setting a lowers loss", edit, resources={"gpu": "l4"})])])
    engine = Engine(home, agents=lambda: agent, backend=routing)
    pid = engine.create_project("proj", baseline=baseline, contract=CONTRACT, question="What lowers loss?", budget=1)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    [h] = [n for n in engine.store.nodes(pid) if n.text == "Setting a lowers loss"]
    assert h.status == Status.MERGED
    rt = engine.runtime(pid)
    manifest = json.loads(rt.repo.show_file(h.prereg_commit, ".autoresearch/project.json"))
    assert manifest["resources"] == {"gpu": "l4"}
    types = {b["allocationPolicy"]["instances"][0]["policy"]["machineType"] for b in fake.bodies}
    assert types == {"n2-standard-4", "g2-standard-4"}  # main on the default machine, the change on an L4
    events = [e["message"] for e in engine.store.events(pid)]
    assert any("on g2-standard-4" in m for m in events)


class Unavailable(FunctionBackend):
    """Main scores fine; anything else finds no machines."""

    def __init__(self, fn, main):
        super().__init__(fn)
        self.main = main

    async def run(self, repo, spec):
        if spec.commit != self.main:
            raise ComputeUnavailable("no cloud machine started within 30 minutes")
        return await super().run(repo, spec)


def test_engine_parks_work_when_machines_are_unavailable(tmp_path, project):
    baseline = tmp_path / "baseline"
    agent = ScriptedAgent([ScriptedQuestion("What lowers loss?", [
        ScriptedHypothesis("Setting a lowers loss",
                           lambda wt: (wt / "config.json").write_text('{"a": 0.5, "crash": 0}\n'))])])
    backend = Unavailable(lambda read, seed, split: {"loss": 1.0}, None)
    engine = Engine(tmp_path / "home3", agents=lambda: agent, backend=backend)
    pid = engine.create_project("proj", baseline=baseline, contract=CONTRACT, question="What lowers loss?", budget=1)
    backend.main = engine.runtime(pid).repo.rev("main")
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    [h] = [n for n in engine.store.nodes(pid) if n.text == "Setting a lowers loss"]
    assert h.status == Status.PARKED and "30 minutes" in h.reason and h.verdict is None
    events = engine.store.events(pid)
    assert any(e["kind"] == "paused" and e["message"].startswith("Cloud machines are unavailable") for e in events)
    assert events[-1]["message"].startswith("Paused: machines are unavailable")


def test_engine_pauses_when_main_cant_be_scored(tmp_path, project):
    baseline = tmp_path / "baseline"
    agent = ScriptedAgent([ScriptedQuestion("What lowers loss?", [])])
    backend = Unavailable(lambda read, seed, split: {"loss": 1.0}, "nothing")
    engine = Engine(tmp_path / "home4", agents=lambda: agent, backend=backend)
    pid = engine.create_project("proj", baseline=baseline, contract=CONTRACT, question="What lowers loss?", budget=1)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    assert engine.store.events(pid)[-1]["kind"] == "paused"


# ------------------------------------------------------------------ setup and the API


class FakeRest:
    """Answers setup's REST calls; everything already exists the second time."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.policies: dict[str, dict] = {}
        self.objects: dict = {}
        self.billing: dict = {"billingEnabled": True, "billingAccountName": "billingAccounts/AAA"}

    def put(self, bucket, name, data):
        self.objects[(bucket, name)] = data

    def call(self, method, url, **kw):
        self.calls.append((method, url))
        if url.endswith("/tags/v1"):
            return self.objects.get(("tag", url))  # None: not built yet
        if url.endswith("/billingInfo"):
            if method == "PUT":
                self.billing = {"billingEnabled": True, **kw["json"]}
            return self.billing
        if url == "https://cloudresourcemanager.googleapis.com/v1/projects" and method == "POST":
            self.created = kw["json"]["projectId"]
            return {"name": "operations/cp.1", "done": False}
        if url.endswith("/operations/cp.1"):
            return {"name": "operations/cp.1", "done": True}
        if "cloudresourcemanager.googleapis.com/v1/projects/pastoral-" in url and method == "GET":
            return {"projectNumber": "42"}
        if "services:batchEnable" in url or url.endswith("/repositories"):
            return {"name": "operations/x", "done": True}
        if url.endswith(":getIamPolicy") or url.endswith("/iam") and method == "GET":
            return json.loads(json.dumps(self.policies.get(url.rsplit(":", 1)[0].removesuffix("/iam"), {})))
        if url.endswith(":setIamPolicy"):
            self.policies[url.rsplit(":", 1)[0]] = kw["json"]["policy"]
            return {}
        if url.endswith("/iam") and method == "PUT":
            self.policies[url.removesuffix("/iam")] = kw["json"]
            return {}
        if url.endswith("/builds") and method == "POST":
            return {"metadata": {"build": {"id": "b1"}}}
        if url.endswith("/builds/b1"):
            return {"status": "SUCCESS"}
        if method == "POST" and ("/storage/v1/b" in url or "serviceAccounts" in url) and len(
                [c for c in self.calls if c == (method, url)]) > 3:
            raise cloud.GcpError(409, "already exists")
        return {}


def test_setup_steps(tmp_path):
    from autoresearch.cloud_setup import Setup, _merge

    home = tmp_path / "home"
    home.mkdir()
    rest = FakeRest()
    lines = []
    s = CloudSettings(project="pastoral-test")
    Setup(home, s, say=lines.append, rest=rest).run()
    assert any("Turning on the APIs" in line for line in lines)
    assert sum(1 for m, u in rest.calls if m == "POST" and u.endswith("/builds")) == 2  # cpu and gpu images
    project_policy = rest.policies["https://cloudresourcemanager.googleapis.com/v1/projects/pastoral-test"]
    roles = {b["role"]: b["members"] for b in project_policy["bindings"]}
    assert roles["roles/batch.agentReporter"] == [f"serviceAccount:{s.account('runner')}",
                                                  f"serviceAccount:{s.account('heldout')}"]
    held = rest.policies[f"https://storage.googleapis.com/storage/v1/b/{s.heldout_bucket}"]
    assert held["bindings"] == [{"role": "roles/storage.objectAdmin",
                                 "members": [f"serviceAccount:{s.account('heldout')}"]}]  # never the runner
    policy = {"bindings": [{"role": "r", "members": ["a"]}]}
    assert _merge(policy, {"r": ["a"]}) is False and _merge(policy, {"r": ["b"]}) is True


def test_setup_creates_project_and_links_billing(tmp_path, monkeypatch):
    from autoresearch import cloud_setup
    from autoresearch.cloud_setup import Setup, SetupError

    monkeypatch.setattr(cloud_setup.time, "sleep", lambda s: None)
    home = tmp_path / "home"
    home.mkdir()
    CloudSettings(region="us-east1").save(home)
    rest = FakeRest()
    rest.billing = {"billingEnabled": False}
    lines = []
    s = CloudSettings.load(home)
    Setup(home, s, say=lines.append, rest=rest).run(create_project=True, billing_account="01A-B")
    assert s.project == rest.created and s.project.startswith("pastoral-")
    saved = CloudSettings.load(home)
    assert saved.project == rest.created and saved.region == "us-east1"  # kept the rest of the settings
    assert rest.billing["billingAccountName"] == "billingAccounts/01A-B"
    puts = [u for m, u in rest.calls if m == "PUT" and u.endswith("/billingInfo")]
    first_api = next(i for i, (m, u) in enumerate(rest.calls) if "serviceusage" in u)
    assert rest.calls.index(("PUT", puts[0])) < first_api  # billing before APIs: most need it
    rest2 = FakeRest()
    rest2.billing = {"billingEnabled": False}
    with pytest.raises(SetupError, match="no billing account"):
        Setup(home, CloudSettings(project="pastoral-x"), say=lines.append, rest=rest2).run()


def test_cloud_account_endpoints(tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    from autoresearch import cloud_setup
    from autoresearch.server import Service, create_app

    started = []
    monkeypatch.setattr(cloud_setup, "account_info", lambda region="": {"gcloud": True, "account": "a@b.c",
                                                                        "billing_accounts": [], "projects": []})
    monkeypatch.setattr(cloud_setup, "sign_in", lambda: started.append(1))
    auth = {"Authorization": "Bearer t"}
    with TestClient(create_app(Service(tmp_path), "t")) as c:
        assert c.get("/api/cloud/account", headers=auth).json()["account"] == "a@b.c"
        assert c.post("/api/cloud/signin", headers=auth).json() == {"started": True} and started == [1]
        r = c.post("/api/cloud/setup", json={}, headers=auth)
        assert r.status_code == 400 and "project" in r.text  # nothing chosen
        assert c.post("/api/cloud/setup", json={"billing_account": 5}, headers=auth).status_code == 400


def test_cloud_api(tmp_path):
    from starlette.testclient import TestClient

    from autoresearch.server import Service, create_app

    auth = {"Authorization": "Bearer t"}
    with TestClient(create_app(Service(tmp_path), "t")) as c:
        view = c.get("/api/cloud", headers=auth).json()
        assert view["settings"]["enabled"] is False and view["status"]["spent_today_usd"] == 0
        r = c.post("/api/cloud", json={"project": "pastoral-test", "daily_cap_usd": 10}, headers=auth)
        assert r.status_code == 200 and r.json()["settings"]["bucket"] == "pastoral-test-pastoral"
        assert c.post("/api/cloud", json={"enabled": True}, headers=auth).status_code == 400  # setup first
        assert c.post("/api/cloud", json={"max_machines": 0}, headers=auth).status_code == 400


def test_gpu_allocation_limits(tmp_path):
    home = tmp_path / "home"
    ready_settings(home, allowed_gpus=["l4"], max_gpus=2)
    routing = RoutingBackend(LocalBackend(home / "runs"), CloudBackend(home))
    assert routing.check_resources({"gpu": "l4", "gpus": 2}).startswith("g2-standard-24")
    with pytest.raises(ValueError, match="aren't allowed"):
        routing.check_resources({"gpu": "h100"})
    with pytest.raises(ValueError, match="at most 2"):
        routing.check_resources({"gpu": "l4", "gpus": 4})
    text = routing.describe()
    assert "l4: 1, 2" in text and "h100" not in text.split("counts you may ask for")[1].split(".")[0]
    with pytest.raises(ValueError, match="GPU types"):
        cloud.validate({"allowed_gpus": ["tpu"]}, CloudSettings())
    assert cloud.validate({"allowed_gpus": []}, CloudSettings()).allowed_gpus == []
    ready_settings(home, allowed_gpus=[])
    assert "GPUs are turned off" in routing.describe()


# ------------------------------------------------------------------ limits across projects


class Counting:
    """Wraps an agent and records the most agents at work at once, across every project."""

    peak = 0
    now = 0

    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        return getattr(self.inner, name)

    async def work(self, phase, ctx, tools):
        Counting.now += 1
        Counting.peak = max(Counting.peak, Counting.now)
        try:
            await asyncio.sleep(0.02)
            return await self.inner.work(phase, ctx, tools)
        finally:
            Counting.now -= 1


def test_agent_cap_across_projects(tmp_path, project):
    from autoresearch.jobs import FunctionBackend
    from autoresearch.limits import AgentGate, Limits

    baseline = tmp_path / "baseline"
    home = tmp_path / "home5"
    home.mkdir()
    Limits(max_agents=1).save(home)
    gate = AgentGate(home)
    backend = FunctionBackend(lambda read, seed, split: {"loss": 1.0 - json.loads(read("config.json"))["a"]})

    def script(n):
        return ScriptedAgent([ScriptedQuestion("What lowers loss?", [
            ScriptedHypothesis(f"Setting a to {v} lowers loss",
                               lambda wt, v=v: (wt / "config.json").write_text(f'{{"a": {v}, "crash": 0}}\n'))
            for v in (0.1 * n + 0.1, 0.1 * n + 0.2)])])

    engines, pids = [], []
    for n in range(2):
        agent = Counting(script(n))
        e = Engine(home, agents=lambda agent=agent: agent, backend=backend)
        gate.add(e)
        pids.append(e.create_project(f"p{n}", baseline=baseline, contract=CONTRACT, question="What lowers loss?",
                                     budget=3))
        engines.append(e)
    Counting.peak = Counting.now = 0

    async def both():
        await asyncio.gather(*(e.run(pid) for e, pid in zip(engines, pids)))

    asyncio.run(both())
    assert Counting.peak == 1  # three agents allowed per project, one across both
    for e, pid in zip(engines, pids):
        assert e.errors == []
        hyps = [n for n in e.store.nodes(pid) if n.text.startswith("Setting a")]
        assert len(hyps) == 2 and all(n.status != Status.QUEUED for n in hyps)  # held back, then worked, not dropped
    assert gate.working() == 0


def test_gpus_at_once(tmp_path, project):
    fake = FakeCloud(tmp_path / "cloud")
    backend = backend_for(tmp_path, fake, max_gpus_total=2)
    wt = tmp_path / "gpu-wt"
    project.create_branch("gpu", project.rev("main"))
    project.add_worktree(wt, "gpu")
    (wt / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "run.py"], "resources": {"gpu": "l4"}}')
    commit = project.commit_paths(wt, "gpu", [".autoresearch/project.json"])
    asyncio.run(backend.run(project, JobSpec(commit, (0, 1, 2, 3), ("val",))))
    assert fake.bodies[0]["taskGroups"][0]["parallelism"] == "2"  # two L4s at a time
    assert backend.gpus_in_use == 0 and backend.status()["gpu_hours_today"] > 0
    routing = RoutingBackend(LocalBackend(backend.home / "runs"), backend)
    with pytest.raises(ValueError, match="at most 2"):
        routing.check_resources({"gpu": "l4", "gpus": 4})


def test_usage_api(tmp_path):
    from starlette.testclient import TestClient

    from autoresearch.server import Service, create_app

    auth = {"Authorization": "Bearer t"}
    with TestClient(create_app(Service(tmp_path), "t")) as c:
        view = c.get("/api/usage", headers=auth).json()
        assert view["max_agents"] == 0 and view["agents_working"] == 0 and view["calls_today"] == 0
        assert c.post("/api/usage", json={"max_agents": 4}, headers=auth).json()["max_agents"] == 4
        assert c.post("/api/usage", json={"max_agents": -1}, headers=auth).status_code == 400


def test_setup_waits_for_apis_to_switch_on(tmp_path):
    from autoresearch.cloud_setup import Setup

    class Warming(FakeRest):
        def __init__(self):
            super().__init__()
            self.cold = 2

        def call(self, method, url, **kw):
            if "cloudresourcemanager" in url and self.cold:
                self.cold -= 1
                raise cloud.GcpError(403, "Cloud Resource Manager API has not been used in project x before or it "
                                          "is disabled.")
            return super().call(method, url, **kw)

    home = tmp_path / "home"
    home.mkdir()
    rest = Warming()
    setup = Setup(home, CloudSettings(project="pastoral-test"), say=lambda line: None, rest=rest)
    setup.wait = 0
    setup.run()
    assert rest.cold == 0
