"""Novelty: each hypothesis's own agent searches prior work and labels its claim when it concludes.

There is no separate novelty search after a finding any more. The agent has web search while it designs a trial
(to avoid spending trials on known results) and when it picks its next move; concluding a claim that isn't an
improvement on a target metric needs a label (new, extends, known, contradicts) resting on sources it opened.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from autoresearch import views
from autoresearch.agents import Move, ScriptedAgent, ScriptedQuestion, ToolError, novelty_label
from autoresearch.claude_agent import ClaudeCodeAgent
from autoresearch.engine import Engine
from autoresearch.jobs import FunctionBackend
from autoresearch.models import NodeKind, Phase, Status
from autoresearch.report import findings as findings_text
from test_checks import CONFIG, OPEN, QUESTION, compare, world
from test_engine import CONTRACT, make_engine, standard_script
from test_engine import QUESTION as LOSS_QUESTION

TRUE_PAIRS = "Alignment is higher for true pairs than for shuffled pairs"
PRIOR = [{"title": "The Platonic Representation Hypothesis", "url": "https://arxiv.org/abs/2405.07987"}]
NOTE = "Huh et al. report alignment rising with scale; this shows it against a shuffled control on held-back data."


@pytest.fixture
def open_repo(tmp_path):
    src = tmp_path / "open-baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "run.py"]}')
    (src / "config.json").write_text(json.dumps(CONFIG, indent=2) + "\n")
    return src


def run_open(tmp_path, repo, novelty, contract=OPEN, moves=()):
    plan = compare(TRUE_PAIRS, {"shuffle": False}, {"shuffle": True}, expected=[0.4, 0.6])
    plan.moves = list(moves)
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [plan])], novelty=novelty)
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(world))
    pid = engine.create_project("open", baseline=repo, contract=contract, question=QUESTION, budget=1)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    return engine, pid


def test_the_hypothesis_agent_labels_its_claim_when_it_concludes(tmp_path, open_repo):
    engine, pid = run_open(tmp_path, open_repo, {TRUE_PAIRS: ("extends", NOTE, PRIOR)})
    f1 = engine.store.findings(pid)[0]
    assert (f1.novelty, f1.novelty_note) == ("extends", NOTE)
    assert json.loads(f1.novelty_sources) == PRIOR
    assert not [n for n in engine.store.nodes(pid) if n.origin == "novelty"]  # no separate search any more

    finding = next(e for e in engine.ledger(engine.runtime(pid)) if e.get("label") == "F1")
    assert finding["novelty"] == "extends"  # later agents know what is already known
    [api] = views.findings(engine.store, pid)
    assert (api["novelty"], api["novelty_sources"]) == ("extends", PRIOR)
    assert "novelty: extends (The Platonic Representation Hypothesis)" in findings_text(engine, pid)
    assert any(e["kind"] == "novelty" and "extends prior work" in e["message"] for e in engine.store.events(pid))


def test_with_no_move_the_finding_is_unlabelled(tmp_path, open_repo):
    engine, pid = run_open(tmp_path, open_repo, {})
    assert engine.store.findings(pid)[0].novelty is None


def test_concluding_a_claim_needs_a_label_unless_it_improves_a_target(tmp_path, baseline, open_repo):
    engine, pid = run_open(tmp_path, open_repo, {}, moves=[Move("conclude")])
    h1 = engine.store.node_by_label(pid, "H1")
    assert h1.status == Status.PARKED and "say how this claim stands against prior work" in h1.reason

    engine, _ = make_engine(tmp_path / "target", standard_script(), {"a": -0.05})
    pid = engine.create_project("loss", baseline=baseline, contract=CONTRACT, question=LOSS_QUESTION, budget=1)
    rt = engine.runtime(pid)
    h, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="x",
                          hypothesis_type="improvement")
    assert not engine.needs_novelty(rt, h)
    e, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="y",
                          hypothesis_type="explanation")
    assert engine.needs_novelty(rt, e)


def test_a_label_must_rest_on_sources_and_say_what_was_searched():
    with pytest.raises(ToolError, match="one of new, extends, known, contradicts"):
        novelty_label("novel", "searched", [])
    with pytest.raises(ToolError, match="rests on prior work"):
        novelty_label("known", "the same result appears in prior work", [])
    with pytest.raises(ToolError, match="say in novelty_note"):
        novelty_label("new", "  ", [])
    assert novelty_label("known", "Reported before.", PRIOR)["sources"] == PRIOR


def test_old_novelty_searches_are_set_aside(tmp_path, open_repo):
    engine = Engine(tmp_path / "home", agents=lambda: ScriptedAgent([]), backend=FunctionBackend(world))
    pid = engine.create_project("open", baseline=open_repo, contract=OPEN, question=QUESTION, budget=1)
    rt = engine.runtime(pid)
    old, _ = engine.propose(rt, parent_id=None, kind=NodeKind.QUESTION, origin="novelty", text="Is F1 new?",
                            dedup=False)
    engine._recover(rt)
    old = engine.store.node(old.id)
    assert old.status == Status.PARKED and "own agent now checks prior work" in old.reason


def test_every_agent_can_search_the_web(tmp_path):
    agent = ClaudeCodeAgent(command=["claude"])
    for phase in (Phase.MAP, Phase.HYPOTHESIZE, Phase.DESIGN, Phase.ANALYZE, Phase.CONCLUDE):
        agent.session_id = None
        argv = agent._argv(phase, "prompt", Path(tmp_path / "mcp.json"))
        assert {"WebSearch", "WebFetch"} <= set(argv[argv.index("--tools") + 1].split(","))
        assert {"WebSearch", "WebFetch"} <= set(argv[argv.index("--allowedTools") + 1].split(","))
    agent.session_id = None
    conclude = agent._argv(Phase.CONCLUDE, "prompt", Path(tmp_path / "mcp.json"))
    assert "mcp__autoresearch__conclude_hypothesis" in conclude[conclude.index("--allowedTools") + 1]
    agent.session_id = None
    design = agent._argv(Phase.DESIGN, "prompt", Path(tmp_path / "mcp.json"))
    assert "mcp__autoresearch__download" in design[design.index("--allowedTools") + 1]


KNOWN = ("known", "Montgomery and Vaughan proved this bound in 1973; a check would only confirm a theorem.",
         [{"title": "Brun–Titchmarsh theorem", "url": "https://en.wikipedia.org/wiki/Brun%E2%80%93Titchmarsh_theorem"}])


def test_an_agent_sets_aside_a_known_claim_in_design_without_running_anything(tmp_path, open_repo):
    plan = compare(TRUE_PAIRS, {"shuffle": False}, {"shuffle": True}, expected=[0.4, 0.6])
    plan.set_aside = "prior work already answers it"
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [plan])], novelty={TRUE_PAIRS: KNOWN})
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(world))
    pid = engine.create_project("open", baseline=open_repo, contract=OPEN, question=QUESTION, budget=1)
    asyncio.run(engine.run(pid))
    assert engine.errors == []

    h1 = engine.store.node_by_label(pid, "H1")
    assert h1.status == Status.CLOSED and h1.reason == "set aside before testing: prior work already answers it"
    assert (h1.prereg_commit, h1.treatment_commit, h1.verdict, h1.tested_at) == (None, None, None, None)
    assert engine.store.findings(pid) == []
    assert engine._dry == 0  # nothing ran, so it isn't a dry test either
    entry = next(e for e in engine.ledger(engine.runtime(pid)) if e["label"] == "H1")
    assert entry["prior_work"]["novelty"] == "known" and entry["prior_work"]["sources"] == ["Brun–Titchmarsh theorem"]
    event = next(e for e in engine.store.events(pid) if e["kind"] == "set_aside")
    assert "(Brun–Titchmarsh theorem)" in event["message"]
    row = next(r for r in views.timeline(engine.store, pid) if r["lane"] == "H1" and r["title"].startswith("Set aside"))
    assert row["tone"] == "neutral" and row["detail"].startswith("prior work already answers it")


def test_once_locked_a_trial_runs(tmp_path, open_repo):
    from autoresearch.agents import AgentTools
    from autoresearch.toolserver import mcp_tools_for

    assert "abandon_hypothesis" in mcp_tools_for(Phase.DESIGN)
    engine = Engine(tmp_path / "home", agents=lambda: ScriptedAgent([]), backend=FunctionBackend(world))
    pid = engine.create_project("open", baseline=open_repo, contract=OPEN, question=QUESTION, budget=1)
    rt = engine.runtime(pid)
    h, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="x")
    engine.store.update_node(h.id, prereg_commit="abc123")
    with pytest.raises(ToolError, match="already locked, so it runs"):
        AgentTools(engine, rt, h.id, Phase.DESIGN).abandon_hypothesis("changed my mind")


def test_once_set_aside_nothing_asks_for_a_lock_and_nothing_can_lock(tmp_path, open_repo):
    # Live run, H31: the agent set its claim aside, then the "isn't locked" nudge talked it into locking anyway.
    from autoresearch.agents import AgentTools
    from autoresearch.prompts import nudge

    engine = Engine(tmp_path / "home", agents=lambda: ScriptedAgent([]), backend=FunctionBackend(world))
    pid = engine.create_project("open", baseline=open_repo, contract=OPEN, question=QUESTION, budget=1)
    rt = engine.runtime(pid)
    h, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="x")
    tools = AgentTools(engine, rt, h.id, Phase.DESIGN)
    tools.abandon_hypothesis("a published table answers it", novelty=KNOWN[0], novelty_note=KNOWN[1], sources=KNOWN[2])
    assert nudge(Phase.DESIGN, tools.progress()) is None
    with pytest.raises(ToolError, match="set H1 aside"):
        tools.lock_preregistration(claim="x")
