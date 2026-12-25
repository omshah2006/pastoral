"""The research map: directions decide where agents look, results decide how many each gets.

* The root question's agent draws directions first; every hypothesis names one.
* The next agent goes to the direction with the highest Thompson draw (1 per finding, 0.5 per confirmed surprise).
* A direction with nothing waiting asks for its own ideas; one whose request comes back empty is exhausted.
* A surprise counts only if it shows up again on fresh seeds.
* The map is redrawn after every finding, and once when every direction is quiet; quiet again after that: stop.
"""

import asyncio
import random

import pytest

from autoresearch import engine as engine_mod
from autoresearch import scheduler, views
from autoresearch.agents import AgentTools, ScriptedAgent, ScriptedHypothesis, ScriptedQuestion, ToolError
from autoresearch.models import Direction, Node, NodeKind, Phase, Status
from test_engine import CONTRACT, QUESTION, make_engine, set_value

NO_CHANGE = {"loss": [-0.01, 0.01], "accuracy": [-0.01, 0.01]}
A_HELPS = {"loss": [-0.25, -0.15], "accuracy": [-0.01, 0.01]}
MAP = [("Config settings", "Values in config.json that change the loss."),
       ("Dead ends", "Settings that probably do nothing.")]


def run(tmp_path, baseline, agent, world=None, budget=1, seed=0):
    engine, backend = make_engine(tmp_path, agent, world or {"a": 0.2})
    engine.rng = random.Random(seed)
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=budget)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    return engine, backend, pid


def staffed(engine, pid):
    return [e["message"].split()[0] for e in engine.store.events(pid) if e["kind"] == "staffed"]


def kinds(engine, pid):
    return [e["kind"] for e in engine.store.events(pid)]


def node(engine, pid, label):
    return engine.store.node_by_label(pid, label)


# -- drawing the map ---------------------------------------------------------------------


def test_the_root_question_draws_the_map_and_every_idea_names_a_direction(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), direction="D1", expected=A_HELPS),
        ScriptedHypothesis("Setting noop changes loss", set_value("noop", 1), direction="d2", expected=NO_CHANGE),
    ], directions=MAP)])
    engine, _, pid = run(tmp_path, baseline, agent)
    d1, d2 = engine.store.directions(pid)
    assert (d1.label, d1.name, d1.origin) == ("D1", "Config settings", "plan")
    assert node(engine, pid, "H1").direction_id == d1.id
    assert node(engine, pid, "H2").direction_id == d2.id  # labels ignore case
    q1 = node(engine, pid, "Q1")
    assert q1.reason == "opened D1, D2; proposed 2 hypotheses"
    phases = [e["message"] for e in engine.store.events(pid) if e["kind"] == "phase" and e["message"].startswith("Q1")]
    assert phases[:2] == ["Q1: survey -> map", "Q1: map -> hypothesize"]


def test_with_a_map_an_idea_must_name_an_open_direction(tmp_path, baseline):
    engine, _ = make_engine(tmp_path, ScriptedAgent([]), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1,
                                directions=MAP)
    rt = engine.runtime(pid)
    q1 = node(engine, pid, "Q1")
    tools = AgentTools(engine, rt, q1.id, Phase.HYPOTHESIZE)
    with pytest.raises(ToolError, match=r"name the direction.*D1 \(Config settings\), D2 \(Dead ends\)"):
        tools.propose_hypothesis("Setting a reduces loss")
    with pytest.raises(ToolError, match="'D9' is not an open direction"):
        tools.propose_hypothesis("Setting a reduces loss", direction="D9")
    assert tools.propose_hypothesis("Setting a reduces loss", direction="D1") == "H1"
    # A map from the brief means the root question doesn't draw one.
    assert [d.origin for d in engine.store.directions(pid)] == ["brief", "brief"]


def test_directions_with_the_same_name_are_refused(tmp_path, baseline):
    engine, _ = make_engine(tmp_path, ScriptedAgent([]), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1,
                                directions=MAP)
    with pytest.raises(ToolError, match="D1 is already 'Config settings'"):
        engine.add_direction(pid, "config  SETTINGS!", origin="plan")


# -- allocation by results ------------------------------------------------------------------


def _record(**kw):
    return scheduler.DirectionRecord(**kw)


def test_thompson_draws_favor_directions_that_pay_off_and_still_try_new_ones():
    dirs = [Direction(i, 1, f"D{i}", f"d{i}", "", "open", "plan", None, None, "") for i in (1, 2, 3)]
    records = {1: _record(tests=3, findings=2, reward=2.0),  # paying off
               2: _record(tests=4, reward=0.0, dry=4),  # nothing yet, not quiet
               3: _record()}  # untried
    rng = random.Random(1)
    firsts = [scheduler.pick_directions(dirs, records, rng)[0].label for _ in range(2000)]
    share = {label: firsts.count(label) / len(firsts) for label in ("D1", "D2", "D3")}
    assert share["D1"] > share["D3"] > share["D2"] > 0.0  # results lead, but nothing is starved by chance


def test_a_surprise_earns_half_a_finding_and_quiet_directions_get_no_agents():
    def n(i, status, surprise=None):
        return Node(id=i, project_id=1, kind="hypothesis", label=f"H{i}", parent_id=None, origin="hypothesize",
                    text="", hypothesis_type="improvement", normalized=str(i), phase="done", status=status,
                    reason=None, relevance=0.5, decisiveness=0.5, est_cost=1, score=1, rank_override=None,
                    duplicate_of=None, branch=None, baseline_commit=None, prereg_commit=None, treatment_commit=None,
                    seeds_used=5, verdict="refuted", discovery=None, replication=None, analysis=None,
                    agent_session=None, created_at="", updated_at="", direction_id=1, surprise=surprise,
                    tested_at=f"2026-01-01T00:00:{i:02d}")

    d = Direction(1, 1, "D1", "x", "", "open", "plan", None, None, "")
    tests = [n(1, Status.MERGED), n(2, Status.CLOSED, "confirmed"), n(3, Status.CLOSED, "unconfirmed")]
    r = scheduler.direction_records([d], tests)[1]
    assert (r.tests, r.findings, r.surprises, r.reward, r.dry) == (3, 1, 1, 1.5, 1)
    quiet = scheduler.direction_records([d], tests + [n(i, Status.CLOSED) for i in range(4, 8)])[1]
    assert quiet.dry == scheduler.QUIET_AFTER and quiet.quiet
    assert scheduler.pick_directions([d], {1: quiet}, random.Random(0)) == []
    # Run starts the count over: tests before the reset don't count toward going quiet.
    reset = Direction(1, 1, "D1", "x", "", "open", "plan", None, "2026-01-01T00:00:06", "")
    assert scheduler.direction_records([reset], tests + [n(i, Status.CLOSED) for i in range(4, 8)])[1].dry == 2


def test_more_agents_go_to_the_direction_that_pays_off(tmp_path, baseline):
    # D1's ideas all work (each adds to "a" or "b"); D2's never do. Both start with one idea, and D1 has more
    # ideas in it than D2 gets duds before it goes quiet.
    wins = [ScriptedHypothesis(f"Setting b to {i} reduces loss", set_value("b", i), direction="D1",
                               expected={"loss": [-0.1 * i - 0.05, -0.1 * i + 0.15], "accuracy": [-0.01, 0.01]})
            for i in range(2, 8)]
    duds = [ScriptedHypothesis(f"Setting noop to {i} changes loss", set_value("noop", i), direction="D2",
                               expected=NO_CHANGE) for i in range(2, 6)]
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), direction="D1", expected=A_HELPS),
        ScriptedHypothesis("Setting noop changes loss", set_value("noop", 1), direction="D2", expected=NO_CHANGE),
    ], directions=MAP)], ideas={"D1": [[h] for h in wins], "D2": [[h] for h in duds]})
    engine, _, pid = run(tmp_path, baseline, agent, world={"a": 0.2})
    d1, d2 = engine.store.directions(pid)
    tested = [n for n in engine.store.nodes(pid, kind=NodeKind.HYPOTHESIS) if n.tested_at]
    on = {d.id: sum(n.direction_id == d.id for n in tested) for d in (d1, d2)}
    assert on[d1.id] > on[d2.id]
    # D2 went quiet after its run of duds; D1 ran out of ideas. Then the map was redrawn once and the run stopped.
    records = scheduler.direction_records([d1, d2], engine.store.nodes(pid))
    assert records[d2.id].quiet and records[d2.id].dry >= 1
    assert kinds(engine, pid)[-1] == "saturated"
    assert "every direction went quiet" in engine.store.events(pid)[-1]["message"]


# -- ideas on demand, redraws and the stop ---------------------------------------------------------


def test_a_direction_with_nothing_waiting_asks_for_its_own_ideas(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [], directions=MAP[:1])], ideas={"D1": [[
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), direction="D1", expected=A_HELPS)]]})
    engine, _, pid = run(tmp_path, baseline, agent)
    asks = [n for n in engine.store.nodes(pid, kind=NodeKind.QUESTION) if n.origin == "ideas"]
    assert asks[0].text == "Propose the next hypotheses for D1: Config settings"
    assert asks[0].direction_id == engine.store.directions(pid)[0].id
    assert node(engine, pid, "H1").parent_id == asks[0].id
    assert node(engine, pid, "H1").status == Status.MERGED
    # Its second request came back empty, so D1 is exhausted rather than asked again and again.
    assert len(asks) == 2 and asks[1].reason == "proposed 0 hypotheses"
    assert views.directions(engine.store, pid)[0]["exhausted"] is True


def test_every_finding_redraws_the_map(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), direction="D1", expected=A_HELPS),
    ], directions=MAP[:1])], redraws=[[("Interactions", "Settings that only help together.")]])
    engine, _, pid = run(tmp_path, baseline, agent)
    redraws = [n for n in engine.store.nodes(pid, kind=NodeKind.QUESTION) if n.origin == "redraw"]
    assert redraws[0].text == "Redraw the research map (after F1)"
    assert redraws[0].reason == "opened D2"
    assert engine.store.directions(pid)[1].origin == "redraw"
    phases = [e["message"] for e in engine.store.events(pid)
              if e["kind"] == "phase" and e["message"].startswith(redraws[0].label + ":")]
    assert phases == [f"{redraws[0].label}: survey -> map", f"{redraws[0].label}: map -> done"]


def test_when_every_direction_is_quiet_the_map_is_redrawn_once_then_the_run_stops(tmp_path, baseline):
    duds = [ScriptedHypothesis(f"Setting noop to {i} changes loss", set_value("noop", i), direction="D1",
                               expected=NO_CHANGE) for i in range(1, 9)]
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, duds[:2], directions=MAP[:1])],
                          ideas={"D1": [duds[2:5], duds[5:]]})
    engine, _, pid = run(tmp_path, baseline, agent)
    events = kinds(engine, pid)
    assert events.count("map_quiet") == 1
    tested = [n for n in engine.store.nodes(pid, kind=NodeKind.HYPOTHESIS) if n.tested_at]
    assert len(tested) == scheduler.QUIET_AFTER  # the rest wait: quiet directions get no agents
    redraw = next(n for n in engine.store.nodes(pid, kind=NodeKind.QUESTION) if n.origin == "redraw")
    assert redraw.text == "Redraw the research map (every direction has gone quiet)"
    assert events[-1] == "saturated" and events.index("map_quiet") < len(events) - 1
    message = engine.store.events(pid)[-1]["message"]
    assert "redrawing the map didn't open a new one" in message and "queued" not in message  # D1 had asked for none

    # Run gives each direction another QUIET_AFTER tests.
    asyncio.run(engine.run(pid))
    assert len([n for n in engine.store.nodes(pid, kind=NodeKind.HYPOTHESIS) if n.tested_at]) == 8


# -- surprises must repeat ----------------------------------------------------------------------------


def test_a_surprise_that_does_not_repeat_on_fresh_seeds_is_noise(tmp_path, baseline):
    # "flaky" helps only on discovery seeds: the first run is far outside the prediction, the repeat isn't.
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting flaky reduces loss", set_value("flaky", 1), direction="D1", expected=NO_CHANGE),
    ], directions=MAP[:1])])
    engine, backend, pid = run(tmp_path, baseline, agent)
    h1 = node(engine, pid, "H1")
    assert h1.surprise == "unconfirmed"
    assert agent.seen == []  # no agent was called to explain noise
    assert "a repeat on 5 fresh seeds didn't, so it was treated as noise" in h1.analysis
    assert "surprise_checked" in kinds(engine, pid)
    assert any(min(spec.seeds) >= 10000 for spec in backend.specs)  # the repeat used fresh seeds


def test_a_surprise_that_repeats_earns_its_direction_half_a_finding(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting b changes nothing", set_value("b", 1), direction="D1", type="explanation",
                           expected=NO_CHANGE),
    ], directions=MAP[:1])])
    engine, _, pid = run(tmp_path, baseline, agent, world={"a": 0.2})
    h1 = node(engine, pid, "H1")
    assert h1.surprise == "confirmed"
    assert [n for n, phase, _ in agent.seen] == ["H1"]  # a confirmed surprise gets an agent's analysis
    record = scheduler.direction_records(engine.store.directions(pid), engine.store.nodes(pid))
    d1 = engine.store.directions(pid)[0]
    assert record[d1.id].reward >= 0.5


# -- retiring ---------------------------------------------------------------------------------------


def test_retiring_a_direction_sets_its_ideas_aside(tmp_path, baseline):
    engine, _ = make_engine(tmp_path, ScriptedAgent([]), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1,
                                directions=MAP)
    rt = engine.runtime(pid)
    q1 = node(engine, pid, "Q1")
    d1, d2 = engine.store.directions(pid)
    engine.propose(rt, parent_id=q1.id, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="Idea one",
                   direction_id=d2.id)
    engine.propose(rt, parent_id=q1.id, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="Idea two",
                   direction_id=d1.id)
    engine.retire_direction(pid, "d2", "the code it tuned is gone")
    assert node(engine, pid, "H1").status == Status.PARKED
    assert node(engine, pid, "H1").reason == "retired: D2 was retired (the code it tuned is gone)"
    engine.retire_idea(pid, "H2", "main no longer has a gradient loop")
    assert node(engine, pid, "H2").reason == "retired: main no longer has a gradient loop"
    with pytest.raises(ToolError, match="H2 is not a waiting hypothesis"):
        engine.retire_idea(pid, "H2", "again")
    with pytest.raises(ToolError, match="D2 is already retired"):
        engine.retire_direction(pid, "D2", "again")
    state = views.project_state(engine.store, pid)
    assert [(d["label"], d["state"]) for d in state["directions"]] == [("D1", "open"), ("D2", "retired")]
    ledger = engine.ledger(rt)
    assert {"direction": "D2", "state": "retired"}.items() <= next(e for e in ledger if e.get("direction") == "D2"
                                                                   and "name" in e).items()



# -- when the agents can't work --------------------------------------------------------------


class Broken(ScriptedAgent):
    """Draws the map, then every later agent fails with a message nobody recognises as a limit."""

    broken = True

    async def work(self, phase, ctx, tools):
        if self.broken and ctx.node != "Q1":
            raise RuntimeError("the provider said something new")
        await super().work(phase, ctx, tools)


def test_agents_failing_in_a_row_pause_the_run_instead_of_asking_for_ideas_forever(tmp_path, baseline):
    agent = Broken([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), direction="D1", expected=A_HELPS),
        ScriptedHypothesis("Setting noop changes loss", set_value("noop", 1), direction="D2", expected=NO_CHANGE),
    ], directions=MAP)], ideas={"D1": [[]], "D2": [[]]})
    engine, _, pid = run(tmp_path, baseline, agent)
    failed = [e for e in engine.store.events(pid) if e["kind"] == "agent_failed"]
    assert len(failed) == engine_mod.FAILURES_TO_PAUSE
    assert kinds(engine, pid)[-1] == "paused"  # the notice when it paused, then the end-of-run summary
    for e in failed:  # none is set aside for good: each waits for the next run
        assert node(engine, pid, e["message"].split(":")[0]).reason.startswith("waiting: ")
    assert len(engine.store.directions(pid)) == len(MAP)  # and no redraw opened directions while it was down

    agent.broken = False  # the provider is back
    asyncio.run(engine.run(pid))
    assert node(engine, pid, "H1").status == Status.MERGED
    assert all(n.status != Status.PARKED or not n.reason.startswith("agent failed")
               for n in engine.store.nodes(pid))


def test_one_failure_is_the_nodes_own(tmp_path, baseline):
    class OnceBroken(ScriptedAgent):
        async def work(self, phase, ctx, tools):
            if ctx.node == "H1":
                raise RuntimeError("bad idea")
            await super().work(phase, ctx, tools)

    agent = OnceBroken([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), direction="D1", expected=A_HELPS),
        ScriptedHypothesis("Setting noop changes loss", set_value("noop", 1), direction="D1", expected=NO_CHANGE),
    ], directions=MAP[:1])])
    engine, _, pid = run(tmp_path, baseline, agent)
    assert node(engine, pid, "H1").status == Status.PARKED and node(engine, pid, "H1").reason.startswith("agent failed")
    assert "paused" not in kinds(engine, pid)


def test_a_redraw_opens_at_most_two_directions_and_the_map_has_a_ceiling(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [], directions=MAP[:1])])
    engine, _, pid = run(tmp_path, baseline, agent)
    for i in range(scheduler.REDRAW_NEW_DIRECTIONS):
        engine.add_direction(pid, f"Idea {i}", origin="redraw", reason="opened by Q9")
    with pytest.raises(ToolError, match="at most"):
        engine.add_direction(pid, "One too many", origin="redraw", reason="opened by Q9")
    while len(engine.store.directions(pid, status="open")) < scheduler.MAX_OPEN_DIRECTIONS:
        engine.add_direction(pid, f"Planned {len(engine.store.directions(pid))}", origin="plan")
    with pytest.raises(ToolError, match="retire one"):
        engine.add_direction(pid, "Fresh idea", origin="redraw", reason="opened by Q10")
    engine.add_direction(pid, "The user's own", origin="user")  # the cap is for redraws, not for you


def test_only_one_redraw_waits_or_runs_at_a_time(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [], directions=MAP[:1])])
    engine, _, pid = run(tmp_path, baseline, agent)
    rt = engine.runtime(pid)
    first = engine._queue_redraw(rt, "after F1")
    assert engine._queue_redraw(rt, "after F2") is None  # one is already waiting
    engine.store.update_node(first.id, status=Status.ACTIVE)
    assert engine._queue_redraw(rt, "after F3") is None  # or running: it reads the map as it stands

    # An interruption that leaves several waiting re-queues only the newest.
    second = engine.propose(rt, parent_id=None, kind=NodeKind.QUESTION, origin="redraw",
                            text="Redraw the research map (after F4)", relevance=1.0, decisiveness=1.0,
                            est_cost=0.0, dedup=False)[0]
    for n in (first, second):
        engine.store.update_node(n.id, status=Status.PARKED, reason="waiting: interrupted before finishing")
    engine._recover(rt)
    assert engine.store.node(first.id).status == Status.PARKED
    assert engine.store.node(first.id).reason.startswith("superseded by")
    assert engine.store.node(second.id).status == Status.QUEUED
