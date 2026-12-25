"""The scripted demo on the real toy project, with real subprocess runs."""

import asyncio
import json

from autoresearch import demo
from autoresearch.engine import Engine
from autoresearch.models import FindingStatus, Status


def test_toy_project_end_to_end(tmp_path):
    engine = Engine(tmp_path / "home", agents=demo.script)
    pid = engine.create_project("toy", baseline=demo.EXAMPLE, contract=demo.CONTRACT, question=demo.QUESTION, budget=4)
    asyncio.run(engine.run(pid))
    assert engine.errors == []

    nodes = {n.text: n for n in engine.store.nodes(pid)}
    scaling = nodes["Standardizing input features reduces validation loss"]
    assert scaling.status == Status.CLOSED and scaling.verdict == "refuted"
    assert json.loads(scaling.discovery)["primary"]["effect"] < 0  # loss got worse

    surprise = nodes["Standardizing features and raising the learning rate 10x reduces validation loss"]
    assert surprise.origin == "surprise" and surprise.parent_id == scaling.id
    assert surprise.status == Status.MERGED

    logging = nodes["Logging every epoch instead of every 5 changes validation loss"]
    assert logging.status == Status.CLOSED and logging.verdict == "refuted"
    assert nodes["standardizing input features reduces validation loss."].status == Status.DUPLICATE

    # The follow-up waited for its parent to merge, so it built on scaled features.
    followup = nodes["Raising the learning rate another 10x (0.005 to 0.05) reduces validation loss"]
    assert followup.status in (Status.MERGED, Status.CLOSED)
    v0 = engine.store.version(pid, 0)["commit_sha"]
    assert followup.baseline_commit != v0

    established = [f for f in engine.store.findings(pid) if f.status == FindingStatus.ESTABLISHED]
    assert len(established) >= 2
    versions = engine.store.versions(pid)
    assert json.loads(versions[-1]["test"])["loss"] < json.loads(versions[0]["test"])["loss"]

    # Running again with nothing left to do doesn't log the same notice twice (a resume makes such reruns).
    asyncio.run(engine.run(pid))
    events = engine.store.events(pid)
    assert events[-1]["kind"] == "idle" and events[-2]["kind"] != "idle"

    # Test-split runs exist only for baseline versions.
    version_dirs = {v["commit_sha"][:12] for v in versions}
    test_dirs = {p.parent.name for p in (engine.home / "runs").glob("*/seed*-val+test")}
    assert test_dirs and test_dirs <= version_dirs
