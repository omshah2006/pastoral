"""Fixes from the first long open-ended run (the second Hardy-Littlewood conjecture, 2026-12-16).

* Each check runs the config it names, read from its own hypothesis's commit, so a later merge that changes
  main's copy of a shared file can't change what an earlier finding measures.
* Without a target, a supported claim whose code conflicts with main replicates on its own branch instead of
  being thrown away and tested again from scratch. Improvements on a target metric are still re-tested.
* A finding never goes stale in a project without a target: other merges don't move what its check measures.
* An analysis can flag a check as flawed; that result never becomes a finding.
* A finding pre-registered to show earlier findings wrong withdraws them once it is established.
"""

import asyncio
import json

from autoresearch.agents import ScriptedAgent, ScriptedHypothesis, ScriptedQuestion, replace_in
from autoresearch.engine import Engine
from autoresearch.jobs import FunctionBackend
from autoresearch.models import FindingStatus, Status
from autoresearch.views import project_state, timeline
from test_checks import CONFIG, OPEN, QUESTION, compute, world
from test_engine import CONTRACT


def write(path, obj):
    def edit(worktree):
        (worktree / path).parent.mkdir(parents=True, exist_ok=True)
        (worktree / path).write_text(json.dumps(obj, indent=2) + "\n")
    return edit


def own(label, claim, overrides, *, condition=None, expected=(1.0, 1.0), **kw):
    """A computation that keeps its own config file, as the skeleton asks."""
    path = f"experiments/{label}.json"
    return ScriptedHypothesis(claim, write(path, CONFIG | overrides),
                              expected={"pass_rate": list(expected)} if expected else None,
                              check={"kind": "computation", "measure": "pass", "config": path,
                                     **({"condition": condition} if condition else {}),
                                     "must_fail": {"broken": True}}, **kw)


def run(tmp_path, repo, hypotheses, *, contract=OPEN, budget=4):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, hypotheses)])
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(world))
    pid = engine.create_project("open", baseline=repo, contract=contract, question=QUESTION, budget=budget)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    return engine, pid


def test_each_check_runs_its_own_config_and_parallel_work_merges_cleanly(tmp_path, repo):
    engine, pid = run(tmp_path, repo, [
        own("H1", "The bound of 5 always holds", {"bound": 5}),
        own("H2", "The bound of 8 always holds", {"bound": 8}),
    ])
    store, git = engine.store, engine.runtime(pid).repo
    assert [n.status for n in store.nodes(pid, kind="hypothesis")] == [Status.MERGED, Status.MERGED]
    assert not [n for n in store.nodes(pid) if n.origin == "rebase"]
    assert json.loads(git.show_file("main", "experiments/H1.json"))["bound"] == 5
    assert json.loads(git.show_file("main", "experiments/H2.json"))["bound"] == 8
    # Each arm names its config in the run pointer, so the code runs exactly that file.
    arms = json.loads(store.node_by_label(pid, "H1").discovery)["arms"]
    assert json.loads(git.show_file(arms["treatment"], ".autoresearch/run.json")) == {"config": "experiments/H1.json"}


def test_a_check_keeps_its_own_settings_after_main_changes_the_shared_file(tmp_path, repo):
    """Two checks on the shared config.json: a later merge rewrites main's copy, and a Doubt of the first finding
    still runs the first hypothesis's settings."""
    engine, pid = run(tmp_path, repo, [
        compute("The bound of 5 always holds", {}, must_fail={"broken": True}, edit=replace_in("config.json", '"bound": 0', '"bound": 5')),
    ], budget=1)
    git = engine.runtime(pid).repo
    # Another change lands on main and sets a bound under which the check fails.
    wt = tmp_path / "wt"
    git.add_worktree(wt, "main", detach=True)
    (wt / "config.json").write_text(json.dumps(CONFIG | {"bound": 50}, indent=2) + "\n")
    git.git("commit", "-qam", "unrelated change", cwd=wt)
    git.fast_forward_main(git.git("rev-parse", "HEAD", cwd=wt))
    git.remove_worktree(wt)

    engine.doubt(pid, "F1")
    asyncio.run(engine.run(pid, restart=False))
    f1 = engine.store.findings(pid)[0]
    assert [d["verdict"] for d in engine.store.doubts(f1.id)] == ["supported"]
    assert f1.status == FindingStatus.ESTABLISHED


def test_a_claim_whose_code_conflicts_with_main_replicates_on_its_own_branch(tmp_path, repo):
    engine, pid = run(tmp_path, repo, [
        compute("The bound of 5 always holds", {}, edit=replace_in("config.json", '"bound": 0', '"bound": 5')),
        compute("The bound of 7 always holds", {}, edit=replace_in("config.json", '"bound": 0', '"bound": 7')),
    ])
    store = engine.store
    nodes = store.nodes(pid, kind="hypothesis")
    assert not [n for n in nodes if n.origin == "rebase"]  # nothing was thrown away and re-tested
    assert [n.status for n in nodes] == [Status.MERGED, Status.MERGED]
    findings = store.findings(pid)
    assert [f.status for f in findings] == [FindingStatus.ESTABLISHED] * 2
    off = [f for f in findings if f.merge_commit is None]
    assert len(off) == 1 and json.loads(off[0].provenance)["off_main"] is True
    node = store.node(off[0].node_id)
    assert "stays off main" in node.reason
    rows = timeline(store, pid)
    assert any(r["title"] == "Code conflicts with main" and r["lane"] == node.label for r in rows)

    # A Doubt of the off-main finding retests it on its own branch.
    engine.doubt(pid, off[0].label)
    asyncio.run(engine.run(pid, restart=False))
    assert [d["verdict"] for d in store.doubts(off[0].id)] == ["supported"]


def test_an_improvement_that_conflicts_is_still_retested_on_main(tmp_path, baseline):
    from test_engine import make_engine, set_value
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting a to 1 reduces loss", set_value("a", 1), relevance=0.9, lever="a"),
        ScriptedHypothesis("Setting a to 2 reduces loss", set_value("a", 2), relevance=0.8, lever="a"),
    ])])
    engine, _ = make_engine(tmp_path, agent, {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=4)
    asyncio.run(engine.run(pid))
    assert [n for n in engine.store.nodes(pid) if n.origin == "rebase"]


def test_findings_dont_go_stale_without_a_target(tmp_path, repo):
    engine, pid = run(tmp_path, repo, [
        own("H1", "The bound of 5 always holds", {"bound": 5}),
        own("H2", "The bound of 6 always holds", {"bound": 6}),
        own("H3", "The bound of 7 always holds", {"bound": 7}),
        own("H4", "The bound of 8 always holds", {"bound": 8}),
    ])
    assert engine.store.current_version(pid) - engine.store.findings(pid)[0].measured_on_version >= OPEN.stale_after
    assert not any(engine.is_stale(pid, f) for f in engine.store.findings(pid))
    assert not any(f["stale"] for f in project_state(engine.store, pid)["findings"])


def test_a_flagged_check_never_becomes_a_finding(tmp_path, repo):
    engine, pid = run(tmp_path, repo, [
        own("H1", "The bound of 5 always holds", {"bound": 5}, flag="it passes through the trivial window k = 1",
            expected=None),
    ])
    h1 = engine.store.node_by_label(pid, "H1")
    assert json.loads(h1.discovery)["verdict"] == "supported"
    assert h1.status == Status.CLOSED
    assert h1.reason == "supported, but the check is flawed: it passes through the trivial window k = 1"
    assert engine.store.findings(pid) == []


def test_a_check_that_cant_fail_is_refuted(tmp_path, repo):
    engine, pid = run(tmp_path, repo, [own("H1", "Anything holds", {"vacuous": True})])
    h1 = engine.store.node_by_label(pid, "H1")
    assert h1.status == Status.CLOSED and "where it must fail" in h1.reason
    assert engine.store.findings(pid) == []


def test_a_finding_that_shows_another_wrong_withdraws_it(tmp_path, repo):
    engine, pid = run(tmp_path, repo, [own("H1", "The bound of 5 always holds", {"bound": 5})], budget=1)
    agent = ScriptedAgent([ScriptedQuestion("Is F1 sound?", [
        own("H2", "F1 is degenerate", {"bound": 6}, invalidates=["F1"]),
    ])])
    engine.agents = lambda: agent
    engine.ask(pid, "Is F1 sound?")
    asyncio.run(engine.run(pid))
    store = engine.store
    f1, f2 = store.findings(pid)[:2]
    assert (f1.status, f2.status) == (FindingStatus.WITHDRAWN, FindingStatus.ESTABLISHED)
    assert [d["verdict"] for d in store.doubts(f1.id)] == ["withdrawn"]
    assert store.node(f1.node_id).status == Status.REVERTED
    assert "withdrew F1" in store.node(f2.node_id).reason
    assert any(r["title"] == "F1 withdrawn" for r in timeline(store, pid))


def test_the_skeleton_runs_the_config_the_pointer_names(tmp_path):
    import subprocess
    import sys

    from autoresearch.lead import DEFAULTS, write_skeleton
    folder = write_skeleton(tmp_path / "skel", DEFAULTS | {"name": "skel", "question": "q"})
    (folder / "experiments").mkdir()
    (folder / "experiments" / "H1.py").write_text(
        "def run(config, *, seed, split, heldout=None):\n    return {'bound_ok': float(config['bound'] < 10)}\n")
    (folder / "experiments" / "H1.json").write_text('{"module": "experiments.H1", "bound": 5}\n')

    def measures():
        out = tmp_path / "m.jsonl"
        subprocess.run([sys.executable, "run.py", "--seed", "0", "--splits", "val", "--out", str(out)], cwd=folder,
                       check=True)
        return [json.loads(line) for line in out.read_text().splitlines()]

    assert measures() == [{"split": "val", "metric": "ready", "value": 1.0}]  # no pointer: config.json
    (folder / ".autoresearch" / "run.json").write_text('{"config": "experiments/H1.json"}\n')
    assert measures() == [{"split": "val", "metric": "bound_ok", "value": 1.0}]
