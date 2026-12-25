"""Hypotheses as branches: an agent owns a hypothesis over trials, forks sub-hypotheses and merges them back.

* Refine: the agent runs another pre-registered trial on the same branch.
* Fork: a sub-hypothesis branches from its parent's code. The parent's agent works it itself (same agent, same
  folder) or hands it to another agent; a confirmed result merges back into the parent, never into main.
* A hypothesis can't conclude while a sub-hypothesis is open; an agent waiting for one doesn't use the budget.
* With no move, the platform applies the verdict as before.
"""

import asyncio
import json

from autoresearch.agents import Context, Move, ScriptedAgent, ScriptedQuestion
from autoresearch.contract import Contract
from autoresearch.engine import Engine
from autoresearch.jobs import FunctionBackend
from autoresearch.models import NodeKind, Phase, Status
from autoresearch.prompts import phase_message
from autoresearch.views import node_detail, timeline
from test_checks import OPEN, QUESTION, world
from test_correctness import own


# Concluding a claim in an open project needs a novelty label from the agent's own search of prior work.
LABELS = {"The bound of 5 always holds": ("new", "No prior bound on this quantity turned up.", [])}


def run(tmp_path, repo, hypotheses, *, budget=4):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, hypotheses)], novelty=LABELS)
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(world))
    pid = engine.create_project("open", baseline=repo, contract=OPEN, question=QUESTION, budget=budget)
    asyncio.run(asyncio.wait_for(engine.run(pid), 120))  # a deadlock fails the test instead of hanging it
    assert engine.errors == []
    return engine, pid, agent


def nodes(engine, pid):
    return {n.label: n for n in engine.store.nodes(pid, kind=NodeKind.HYPOTHESIS)}


def test_an_agent_refines_its_hypothesis_over_trials(tmp_path, repo):
    engine, pid, agent = run(tmp_path, repo, [
        own("H1", "The bound of 20 always holds", {"bound": 20}, expected=(0.0, 1.0), moves=[
            Move("refine", own("H1", "The bound of 5 always holds", {"bound": 5}, expected=(0.0, 1.0)),
                 reason="20 fails on every third seed; try 5"),
        ]),
    ])
    store, git = engine.store, engine.runtime(pid).repo
    h1 = nodes(engine, pid)["H1"]
    assert h1.status == Status.MERGED and h1.trial == 2
    [t1] = store.trials(h1.id)
    assert t1["verdict"] == "refuted" and t1["outcome"] == "20 fails on every third seed; try 5"
    assert json.loads(store.prereg(h1.id)["body"])["claim"] == "The bound of 5 always holds"
    # Each trial has its own pre-registration file, and both reach main with the branch.
    assert json.loads(git.show_file("main", ".autoresearch/preregistrations/H1.json"))["claim"] == \
        "The bound of 20 always holds"
    assert json.loads(git.show_file("main", ".autoresearch/preregistrations/H1.t2.json"))["claim"] == \
        "The bound of 5 always holds"
    [finding] = store.findings(pid)
    assert finding.claim == "The bound of 5 always holds"
    assert json.loads(finding.provenance)["trials"] == 2  # exploration is on the record
    # The second decision saw the first trial.
    second = [d for label, d in agent.decided if label == "H1"][1]
    assert second["trial"] == 2 and second["trials"][0]["verdict"] == "refuted"
    titles = [r["title"] for r in timeline(store, pid) if r["lane"] == "H1"]
    assert "Refine → trial 2" in titles and "Trial 2" in titles
    assert [t["verdict"] for t in node_detail(store, pid, "H1")["trials"]] == ["refuted"]


def test_an_agent_forks_a_sub_hypothesis_works_it_itself_and_merges_it_back(tmp_path, repo):
    engine, pid, agent = run(tmp_path, repo, [
        own("H1", "The bound of 5 always holds", {"bound": 5}, moves=[
            Move("fork", own("H2", "The bound of 3 always holds", {"bound": 3}), reason="a smaller bound first"),
            Move("conclude", reason="the lemma is in"),
        ]),
    ])
    store, git = engine.store, engine.runtime(pid).repo
    hs = nodes(engine, pid)
    h1, h2 = hs["H1"], hs["H2"]
    assert h2.origin == "fork" and h2.parent_id == h1.id
    assert h2.worktree == "H1"  # the same agent, in the same folder, so its session carries over
    assert h2.status == Status.MERGED and h2.reason == "confirmed as F1; merged into H1"
    assert h1.status == Status.MERGED
    f1, f2 = store.findings(pid)
    assert (f1.claim, f1.merge_commit) == ("The bound of 3 always holds", None)  # a step inside H1, off main
    assert json.loads(f1.provenance)["parent"] == "H1"
    assert f2.claim == "The bound of 5 always holds" and f2.merge_commit
    # H2's code reached main only through H1.
    assert json.loads(git.show_file("main", "experiments/H2.json"))["bound"] == 3
    assert git._run(["merge-base", "--is-ancestor", git.rev("h/H2"), git.rev("h/H1")], None, check=False).returncode == 0
    # H1's next decision saw H2 merged.
    decisions = [d for label, d in agent.decided if label == "H1"]
    assert decisions[1]["children"][0]["status"] == Status.MERGED
    rows = timeline(store, pid)
    fork_row = next(r for r in rows if r["lane"] == "H1" and r["title"] == "Fork → H2")
    assert next(r for r in rows if r["lane"] == "H2")["fork"] == fork_row["id"]
    assert any(r["lane"] == "H1" and r["joins"] == ["H2"] for r in rows)


def test_a_delegated_fork_runs_on_another_agent_while_its_parent_waits_without_using_the_budget(tmp_path, repo):
    engine, pid, _ = run(tmp_path, repo, [
        own("H1", "The bound of 5 always holds", {"bound": 5}, moves=[
            Move("fork", own("H2", "The bound of 3 always holds", {"bound": 3}), delegate=True),
            Move("wait"),  # the sub-hypothesis is done by now: no move applies the verdict
        ]),
    ], budget=1)
    hs = nodes(engine, pid)
    assert hs["H2"].worktree == "H2"  # its own agent, its own folder
    assert hs["H2"].status == Status.MERGED and hs["H1"].status == Status.MERGED
    kinds = [e["kind"] for e in engine.store.events(pid) if e["node_id"] == hs["H1"].id]
    assert "waiting" in kinds and "fork_merged" in kinds


def test_a_refuted_sub_hypothesis_comes_back_as_a_result_without_code(tmp_path, repo):
    engine, pid, agent = run(tmp_path, repo, [
        own("H1", "The bound of 5 always holds", {"bound": 5}, moves=[
            Move("fork", own("H2", "The bound of 30 always holds", {"bound": 30}, expected=(0.0, 1.0))),
            Move("conclude"),
        ]),
    ])
    hs = nodes(engine, pid)
    git = engine.runtime(pid).repo
    assert hs["H2"].status == Status.CLOSED and hs["H2"].reason.startswith("refuted")
    assert hs["H1"].status == Status.MERGED
    assert [f.claim for f in engine.store.findings(pid)] == ["The bound of 5 always holds"]
    assert "experiments/H2.json" not in git.git("ls-tree", "-r", "--name-only", "main")
    assert git._run(["merge-base", "--is-ancestor", git.rev("h/H2"), git.rev("h/H1")], None, check=False).returncode == 1
    assert [d for label, d in agent.decided if label == "H1"][1]["children"][0]["status"] == Status.CLOSED


def test_abandoning_a_hypothesis_sets_aside_its_waiting_forks(tmp_path, repo):
    engine, pid, _ = run(tmp_path, repo, [
        own("H1", "The bound of 5 always holds", {"bound": 5}, moves=[
            Move("abandon", reason="not worth it", also=[own("H2", "The bound of 3 always holds", {"bound": 3})]),
        ]),
    ], budget=1)
    hs = nodes(engine, pid)
    assert hs["H1"].status == Status.CLOSED and hs["H1"].reason == "abandoned: not worth it"
    assert hs["H2"].status == Status.PARKED and "abandoned" in hs["H2"].reason
    assert engine.store.findings(pid) == []


def test_only_a_supported_trial_can_conclude(tmp_path, repo):
    engine, pid, _ = run(tmp_path, repo, [
        own("H1", "The bound of 20 always holds", {"bound": 20}, expected=(0.0, 1.0), moves=[Move("conclude")]),
    ])
    h1 = nodes(engine, pid)["H1"]
    assert h1.status == Status.PARKED and "only a supported trial can conclude" in h1.reason


def test_without_a_move_the_verdict_applies_as_before(tmp_path, repo):
    engine, pid, agent = run(tmp_path, repo, [own("H1", "The bound of 5 always holds", {"bound": 5})])
    h1 = nodes(engine, pid)["H1"]
    assert h1.status == Status.MERGED and h1.trial == 1
    assert [label for label, _ in agent.decided] == ["H1"]  # one CONCLUDE call, no move


def test_an_interrupted_run_sets_aside_open_forks_and_restarts_their_parent(tmp_path, repo):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [])])
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(world))
    pid = engine.create_project("open", baseline=repo, contract=OPEN, question=QUESTION, budget=1)
    rt = engine.runtime(pid)
    h1, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="Parent claim")
    h2, _ = engine.propose(rt, parent_id=h1.id, kind=NodeKind.HYPOTHESIS, origin="fork", text="Child claim")
    engine.store.update_node(h1.id, status=Status.ACTIVE)
    engine._recover(rt)
    assert engine.store.node(h1.id).status == Status.QUEUED
    child = engine.store.node(h2.id)
    assert child.status == Status.PARKED and "interrupted" in child.reason


def test_the_conclude_message_lists_the_moves_trials_and_sub_hypotheses():
    ctx = Context(project="p", node="H1", kind="hypothesis", text="The bound holds", hypothesis_type="explanation",
                  baseline_version=0, contract=Contract.from_json(OPEN.to_json()), ledger=[], trial=2,
                  trials=[{"trial": 1, "claim": "The bound of 20 holds", "verdict": "refuted", "reason": "fails",
                           "then": "try 5"}],
                  children=[{"label": "H2", "claim": "A lemma", "status": "merged", "reason": "confirmed as F1"}],
                  verdict={"verdict": "supported", "reason": "passed every run"})
    text = phase_message(Phase.CONCLUDE, ctx)
    for needle in ("Phase: conclude", "conclude_hypothesis", "refine_hypothesis", "fork_hypothesis",
                   "abandon_hypothesis", "trial 1: The bound of 20 holds -> refuted", "H2: A lemma -> merged",
                   "merges it into main"):
        assert needle in text
    sub = phase_message(Phase.DESIGN, Context(**{**ctx.__dict__, "parent": "H7"}))
    assert "starts from H7's code" in sub and "This is trial 2" in sub
