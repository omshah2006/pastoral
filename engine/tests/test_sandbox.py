"""Experiment runs are sandboxed: held-back data is readable only by runs allowed to see it.

A run can write only to its own output folder, can't read the engine's home folder (the database holds held-back
results), and can read the project's held-back folder only when its splits include the project's holdout split.
"""

import asyncio
import json
import socket
import threading

import pytest

from autoresearch.agents import Move, ScriptedAgent, ScriptedQuestion
from autoresearch.contract import Contract
from autoresearch.engine import Engine, EngineError
from autoresearch.gitrepo import Repo
from autoresearch.jobs import FunctionBackend, JobSpec, LocalBackend, sandbox_available
from test_checks import CONFIG, OPEN, QUESTION, compare, world

PROBE = '''
import argparse, json, os, socket, tempfile
ap = argparse.ArgumentParser()
ap.add_argument("--seed"); ap.add_argument("--splits"); ap.add_argument("--out")
args = ap.parse_args()
probe = json.load(open("probe.json"))

def attempt(fn):
    try:
        fn()
        return 1.0
    except Exception:
        return 0.0

def connect():
    socket.create_connection(("127.0.0.1", probe["port"]), timeout=2).close()

results = {
    "read_heldout": attempt(lambda: open(probe["heldout_file"]).read()),
    "env_heldout": 1.0 if os.environ.get("AUTORESEARCH_HELDOUT") == probe["heldout"] else 0.0,
    "read_db": attempt(lambda: open(probe["db"], "rb").read()),
    "write_outside": attempt(lambda: open(probe["outside"], "w").write("x")),
    "write_tmp": attempt(lambda: tempfile.NamedTemporaryFile().close()),
    "net": attempt(connect),
    "write_cache": attempt(lambda: open(os.path.join(os.environ["AUTORESEARCH_CACHE"], "model.bin"), "w").write("w")),
    "read_heldout_cache": attempt(lambda: open(probe["heldout_cache_file"]).read()),
}
with open(args.out, "w") as out:
    for split in args.splits.split(","):
        for k, v in results.items():
            out.write(json.dumps({"split": split, "metric": k, "value": v}) + "\\n")
'''

needs_sandbox = pytest.mark.skipif(not sandbox_available(), reason="sandbox-exec is unavailable here")


@pytest.fixture
def listener():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    stop = threading.Event()

    def serve():
        server.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = server.accept()
                conn.close()
            except OSError:
                pass

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    yield server.getsockname()[1]
    stop.set()
    t.join()
    server.close()


def setup(tmp_path, port, network=True):
    home = tmp_path / "home"
    heldout = home / "projects" / "p" / "heldout"
    heldout.mkdir(parents=True)
    (heldout / "labels.csv").write_text("secret\n")
    (home / "autoresearch.db").write_text("results")
    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text(json.dumps({"entrypoint": ["python", "run.py"],
                                                                     "network": network}))
    (src / "run.py").write_text(PROBE)
    (src / "probe.json").write_text(json.dumps({
        "heldout": str(heldout), "heldout_file": str(heldout / "labels.csv"), "db": str(home / "autoresearch.db"),
        "outside": str(home / "planted.txt"), "port": port,
        "heldout_cache_file": str(home / "projects" / "p" / "cache" / "heldout" / "model.bin")}))
    repo = Repo.create(home / "projects" / "p" / "repo", src)
    return home, heldout, repo


def run_once(home, heldout, repo, splits, allowed, sandbox=True):
    backend = LocalBackend(home / "runs", sandbox=sandbox)
    spec = JobSpec(repo.rev("main"), (0,), splits, heldout_dir=str(heldout), heldout_allowed=allowed,
                   cache_dir=str(home / "projects" / "p" / "cache"))
    [outcome] = asyncio.run(backend.run(repo, spec))
    assert outcome.ok, outcome.error
    return outcome.metrics[splits[0]]


def test_without_the_sandbox_the_probe_reaches_everything(tmp_path, listener):
    """The control: the probe can see each thing the sandbox hides, so the sandbox tests below mean something."""
    home, heldout, repo = setup(tmp_path, listener)
    seen = run_once(home, heldout, repo, ("val",), allowed=False, sandbox=False)
    assert seen["read_heldout"] == seen["read_db"] == seen["write_outside"] == seen["net"] == 1.0
    assert seen["env_heldout"] == 0.0  # the variable is only set for runs allowed to read it


@needs_sandbox
def test_a_discovery_run_cannot_see_held_back_data_or_leave_files_behind(tmp_path, listener):
    home, heldout, repo = setup(tmp_path, listener)
    seen = run_once(home, heldout, repo, ("val",), allowed=False)
    assert seen["read_heldout"] == 0.0 and seen["env_heldout"] == 0.0
    assert seen["read_db"] == 0.0  # the database holds held-back results
    assert seen["write_outside"] == 0.0 and not (home / "planted.txt").exists()
    assert seen["write_tmp"] == 1.0 and seen["net"] == 1.0
    assert seen["write_cache"] == 1.0  # downloaded models can be kept
    assert (home / "projects" / "p" / "cache" / "open" / "model.bin").exists()


@needs_sandbox
def test_a_held_back_run_can_read_it_but_still_cannot_copy_it_out(tmp_path, listener):
    home, heldout, repo = setup(tmp_path, listener)
    seen = run_once(home, heldout, repo, ("test",), allowed=True)
    assert seen["read_heldout"] == 1.0 and seen["env_heldout"] == 1.0
    assert seen["write_outside"] == 0.0 and seen["read_db"] == 0.0
    assert seen["write_cache"] == 1.0  # into its own cache...
    later = run_once(home, heldout, repo, ("val",), allowed=False)
    assert later["read_heldout_cache"] == 0.0  # ...which an ordinary run can't read


@needs_sandbox
def test_a_project_can_turn_the_network_off(tmp_path, listener):
    home, heldout, repo = setup(tmp_path, listener, network=False)
    assert run_once(home, heldout, repo, ("val",), allowed=False)["net"] == 0.0


def test_the_held_back_folder_must_live_outside_the_baseline(tmp_path):
    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "run.py"]}')
    (src / "config.json").write_text("{}")
    (src / "heldout").mkdir()
    engine = Engine(tmp_path / "home", agents=lambda: None, backend=FunctionBackend(lambda r, s, sp: {}))
    with pytest.raises(EngineError, match="keep the held-back folder outside the baseline folder"):
        engine.create_project("p", baseline=src, contract=Contract(), question="q", budget=1, heldout=src / "heldout")
    outside = tmp_path / "held"
    outside.mkdir()
    (outside / "labels.csv").write_text("secret")
    pid = engine.create_project("p", baseline=src, contract=Contract(), question="q", budget=1, heldout=outside)
    rt = engine.runtime(pid)
    assert (rt.heldout / "labels.csv").read_text() == "secret"
    assert not (rt.repo.path / "labels.csv").exists()  # never in the repository agents read


def test_only_runs_on_the_holdout_split_may_read_held_back_data(tmp_path):
    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "run.py"]}')
    (src / "config.json").write_text(json.dumps(CONFIG))
    held = tmp_path / "held"
    held.mkdir()
    # A second trial: a result refined over trials is confirmed on held-back data before it counts.
    claim = "True pairs align more than shuffled pairs"
    plan = compare(claim, {"shuffle": False}, {"shuffle": True}, expected=[0.4, 0.6])
    plan.moves = [Move("refine", plan=compare(claim, {"shuffle": False}, {"shuffle": True}, expected=[0.4, 0.6]))]
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [plan])])
    backend = FunctionBackend(world)
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=backend)
    pid = engine.create_project("p", baseline=src, contract=OPEN, question=QUESTION, budget=1, heldout=held)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    assert {(spec.splits, spec.heldout_allowed) for spec in backend.specs} == {(("val",), False), (("test",), True)}
    assert all(spec.heldout_dir == str(engine.runtime(pid).heldout) for spec in backend.specs)
