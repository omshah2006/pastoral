"""The rules that keep agent tokens on decisions that need judgment.

* Ideas are generated on demand: questions the agents opened wait while enough untested ideas are queued.
* Each hypothesis names a lever; a lever may have only 2 ideas waiting, and ranks lower as it fails.
* A sweep tests many settings of one lever as a single hypothesis.
* An agent analyzes a result only when it falls outside the pre-registered prediction.
* After a run of tests with no win, no new agents start.
"""

import asyncio
import json

import pytest

from autoresearch import engine as engine_module
from autoresearch import scheduler, views
from autoresearch.agents import AgentTools, ScriptedAgent, ScriptedHypothesis, ScriptedQuestion, ToolError
from autoresearch.contract import Contract, Metric
from autoresearch.models import NodeKind, Phase, Status
from autoresearch.prereg import PreregistrationError, build
from test_engine import CONFIG, CONTRACT, QUESTION, make_engine, set_value

NO_CHANGE = {"loss": [-0.01, 0.01], "accuracy": [-0.01, 0.01]}


@pytest.fixture
def baseline(tmp_path):
    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "unused.py"]}')
    (src / "config.json").write_text(CONFIG)
    return src


def staffed(engine, pid):
    return [e["message"].split()[0] for e in engine.store.events(pid) if e["kind"] == "staffed"]


def run(tmp_path, baseline, agent, world=None, budget=1):
    engine, backend = make_engine(tmp_path, agent, world or {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=budget)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    return engine, backend, pid


# -- ideas on demand ---------------------------------------------------------------


def test_questions_wait_until_the_queue_runs_low(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting noop changes loss", set_value("noop", 1), relevance=1.0, decisiveness=1.0,
                           est_cost=0.1, followup_when="refuted",
                           followups=[ScriptedQuestion("Does anything else change loss?", [])]),
        ScriptedHypothesis("Setting broken reduces loss", set_value("broken", 1), relevance=0.9, est_cost=0.1),
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), relevance=0.8, est_cost=0.1),
        ScriptedHypothesis("Setting b reduces loss", set_value("b", 1), relevance=0.7, est_cost=0.1),
    ])])  # questions cost no compute, so when they may run they run first
    engine, _, pid = run(tmp_path, baseline, agent)
    # With 1 agent, a question the agents opened waits while 3 or more untested ideas are queued.
    # Q2 is opened after H1 with 3 ideas waiting, so it runs only once H2 leaves 2.
    assert staffed(engine, pid) == ["Q1", "H1", "H2", "Q2", "H3", "H4"]


def test_the_users_questions_never_wait(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis(f"Setting noop to {i} changes loss", set_value("noop", i)) for i in range(1, 5)
    ])])
    engine, backend = make_engine(tmp_path, agent, {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1)
    rt = engine.runtime(pid)
    q1 = engine.store.node_by_label(pid, "Q1")
    for i in range(1, 5):
        engine.propose(rt, parent_id=q1.id, kind=NodeKind.HYPOTHESIS, origin="hypothesize",
                       text=f"Idea {i} reduces loss", relevance=0.1)
    engine.store.update_node(q1.id, status=Status.DONE, phase="done")
    engine.ask(pid, "Is the learning rate too low?")
    order = [n.label for n in scheduler.order(engine.store.nodes(pid, status=Status.QUEUED))]
    assert order[0] == "Q2"
    assert engine._next_node(pid, budget=1).label == "Q2"  # 4 ideas waiting, but the user asked


# -- levers ---------------------------------------------------------------------------


def test_a_lever_may_have_only_two_ideas_waiting(tmp_path, baseline):
    engine, _ = make_engine(tmp_path, ScriptedAgent([]), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1)
    rt = engine.runtime(pid)

    def propose(text, lever):
        return engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text=text, lever=lever)[0]

    propose("Ridge 0.1 reduces loss", "Ridge strength")
    propose("Ridge 1 reduces loss", "ridge-strength ")
    with pytest.raises(ToolError, match="'ridge strength' already has 2 untested ideas waiting.*one sweep"):
        propose("Ridge 10 reduces loss", "RIDGE STRENGTH")
    assert propose("Adam reduces loss", "optimizer").lever == "optimizer"


def test_levers_that_keep_failing_rank_lower(tmp_path, baseline):
    engine, _ = make_engine(tmp_path, ScriptedAgent([]), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1)
    rt = engine.runtime(pid)
    for i in range(3):  # three ridge ideas tested, none won
        n, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize",
                              text=f"Ridge {i} reduces loss", lever="ridge")
        engine.store.update_node(n.id, status=Status.CLOSED, verdict="refuted", phase="done")
    ridge, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize",
                              text="Ridge 99 reduces loss", lever="ridge", relevance=0.9, decisiveness=0.9)
    adam, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize",
                             text="Adam reduces loss", lever="optimizer", relevance=0.6, decisiveness=0.6)
    assert ridge.score > adam.score  # the agent rated ridge higher...

    records = scheduler.lever_records(engine.store.nodes(pid))
    assert records["ridge"].tested == 3 and records["ridge"].wins == 0
    assert records["ridge"].payoff == pytest.approx(0.4)
    queued = [n.label for n in scheduler.order(engine.store.nodes(pid, kind="hypothesis", status=Status.QUEUED), records)]
    assert queued == [adam.label, ridge.label]  # ...but its record puts the untried lever first

    item = next(i for i in views.queue(engine.store, pid) if i["label"] == ridge.label)
    assert item["lever_record"] == {"tested": 3, "supported": 0}
    assert item["priority"] == pytest.approx(ridge.score * 0.4)
    ledger = {e["lever"]: e for e in engine.ledger(rt) if "lever" in e}
    assert ledger["ridge"] == {"lever": "ridge", "tested": 3, "supported": 0, "waiting": 1, "priority_factor": 0.4}


def test_a_node_opens_at_most_two_follow_up_questions(tmp_path, baseline):
    engine, _ = make_engine(tmp_path, ScriptedAgent([]), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1)
    rt = engine.runtime(pid)
    h, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="X reduces loss")
    tools = AgentTools(engine, rt, h.id, Phase.ANALYZE)
    tools.propose_question("Why?")
    tools.propose_question("Why not?")
    with pytest.raises(ToolError, match="already opened 2 follow-up questions"):
        tools.propose_question("And then?")


# -- saturation ---------------------------------------------------------------------


def test_a_run_of_tests_with_no_win_stops_new_agents(tmp_path, baseline, monkeypatch):
    monkeypatch.setattr(engine_module, "SATURATED_AFTER", 3)
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis(f"Setting noop to {i} reduces loss", set_value("noop", i), relevance=1 - i / 10)
        for i in range(1, 6)
    ])])
    engine, _, pid = run(tmp_path, baseline, agent)
    assert staffed(engine, pid) == ["Q1", "H1", "H2", "H3"]
    notice = views.project_summary(engine.store, pid)["notice"]
    assert notice["kind"] == "saturated"
    assert notice["message"].startswith("Stopped: the last 3 tests found no improvement")
    assert "2 ideas queued" in notice["message"] and "press Run to test 3 more" in notice["message"]

    asyncio.run(engine.run(pid))  # Run again: another 3 tests at most
    assert staffed(engine, pid)[4:] == ["H4", "H5"]
    assert engine.store.events(pid)[-1]["message"].startswith("Idle: nothing left to run.")


def test_a_win_resets_the_count(tmp_path, baseline, monkeypatch):
    monkeypatch.setattr(engine_module, "SATURATED_AFTER", 2)
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting noop to 1 reduces loss", set_value("noop", 1), relevance=1.0),
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), relevance=0.9),
        ScriptedHypothesis("Setting noop to 2 reduces loss", set_value("noop", 2), relevance=0.8),
        ScriptedHypothesis("Setting b reduces loss", set_value("b", 1), relevance=0.7),
    ])])
    engine, _, pid = run(tmp_path, baseline, agent)
    assert staffed(engine, pid) == ["Q1", "H1", "H2", "H3", "H4"]  # never 2 misses in a row


# -- predictions ------------------------------------------------------------------------


def test_expected_results_get_no_agent_analysis(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), relevance=0.9,
                           expected={"loss": [-0.25, -0.15], "accuracy": [-0.01, 0.01]}),
        ScriptedHypothesis("Setting b reduces loss", set_value("b", 1), expected=NO_CHANGE),
    ])])
    engine, _, pid = run(tmp_path, baseline, agent)
    a, b = engine.store.node_by_label(pid, "H1"), engine.store.node_by_label(pid, "H2")
    assert a.status == b.status == Status.MERGED

    # H1 landed inside its ranges: the platform wrote the analysis and no agent was called.
    assert [node for node, phase, _ in agent.seen] == ["H2"]
    assert a.analysis.startswith("As predicted: loss changed by -0.2")
    prediction = json.loads(a.discovery)["prediction"]
    assert prediction["surprising"] is False and not any(m["outside"] for m in prediction["metrics"])

    # H2 predicted no change and loss fell 0.1: a surprise, so its agent analyzed it.
    prediction = json.loads(b.discovery)["prediction"]
    assert prediction["surprising"] is True
    assert [m["metric"] for m in prediction["metrics"] if m["outside"]] == ["loss"]
    seen = dict((node, results) for node, _, results in agent.seen)
    assert seen["H2"]["prediction"]["surprising"] is True

    titles = {(r["node"], r["title"]) for r in views.timeline(engine.store, pid)}
    assert ("H1", "As predicted") in titles and ("H2", "Analysis written") in titles


def test_predictions_must_cover_every_metric():
    contract = Contract(metrics=(Metric("loss", "min", 0.01), Metric("accuracy", "max", 0.005)))
    with pytest.raises(PreregistrationError, match="missing: accuracy"):
        build({"claim": "x", "expected": {"loss": [-1, 0]}}, label="H1", contract=contract)
    with pytest.raises(PreregistrationError, match="low <= high"):
        build({"claim": "x", "expected": {"loss": [0, -1], "accuracy": [0, 1]}}, label="H1", contract=contract)
    assert build({"claim": "x"}, label="H1", contract=contract).expected == {}  # no ranges: always analyzed


# -- sweeps -------------------------------------------------------------------------------


def test_a_sweep_tests_many_settings_as_one_hypothesis(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Tuning a over 0.5, 1 and 2 reduces loss", None, lever="a", relevance=0.9,
                           sweep={"file": "config.json", "conditions": [{"a": 0.5}, {"a": 1}, {"a": 2}]}),
        ScriptedHypothesis("Tuning c over 1 and 2 reduces loss", None, lever="c",
                           sweep={"file": "config.json", "conditions": [{"c": 1}, {"c": 2}]}),
    ])])
    engine, backend, pid = run(tmp_path, baseline, agent)
    rt = engine.runtime(pid)
    sweep, missing = engine.store.node_by_label(pid, "H1"), engine.store.node_by_label(pid, "H2")

    # One hypothesis, three settings on the discovery seeds; the best was judged, replicated and merged.
    assert sweep.status == Status.MERGED
    record = json.loads(sweep.discovery)["sweep"]
    assert [c["label"] for c in record["conditions"]] == ["a=0.5", "a=1", "a=2"]
    assert record["chosen"] == 2
    effects = [c["effect"] for c in record["conditions"]]
    assert effects == sorted(effects) and effects[2] == pytest.approx(0.4, abs=0.01)
    assert json.loads(rt.repo.show_file("main", "config.json"))["a"] == 2
    assert sweep.treatment_commit == record["conditions"][2]["commit"] == rt.repo.rev(sweep.branch)
    assert rt.repo.git("for-each-ref", "--format=%(refname)", "refs/autoresearch/sweeps/H1").count("\n") == 2
    assert any(e["kind"] == "sweep" and "best of 3 settings was a=2" in e["message"] for e in engine.store.events(pid))
    # Picking the best of three flatters it, so it had to hold up on fresh seeds first.
    prov = json.loads(engine.store.findings(pid)[0].provenance)
    assert prov["confirmation"] == "it was the best of 3 settings" and prov["replication_seeds"][0] >= 10000

    # A setting the config doesn't have is refused before anything runs.
    assert missing.status == Status.CLOSED and "sets 'c', which config.json doesn't have" in missing.reason

    detail = views.node_detail(engine.store, pid, "H1")
    assert detail["sweep"]["chosen"] == 2 and len(detail["sweep"]["conditions"]) == 3


def test_sweep_settings_that_fail_are_skipped(tmp_path, baseline):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Tuning a reduces loss", None, lever="a",
                           sweep={"file": "config.json", "conditions": [{"a": 1, "broken": 1}, {"a": 1}]}),
        ScriptedHypothesis("Breaking things reduces loss", None, lever="broken",
                           sweep={"file": "config.json", "conditions": [{"broken": 1}, {"broken": 2}]}),
    ])])
    engine, _, pid = run(tmp_path, baseline, agent)
    ok, broken = engine.store.node_by_label(pid, "H1"), engine.store.node_by_label(pid, "H2")
    record = json.loads(ok.discovery)["sweep"]
    assert [c["ok"] for c in record["conditions"]] == [False, True] and record["chosen"] == 1
    assert ok.status == Status.MERGED
    assert broken.status == Status.CLOSED and broken.reason.startswith("every sweep setting failed to run")


def test_sweeps_are_validated_when_locked():
    contract = Contract(metrics=(Metric("loss", "min", 0.01),))
    for sweep, message in [
        ({"file": "config.json", "conditions": [{"a": 1}]}, "between 2 and 12"),
        ({"file": ".autoresearch/project.json", "conditions": [{"a": 1}, {"a": 2}]}, "outside .autoresearch"),
        ({"file": "config.yaml", "conditions": [{"a": 1}, {"a": 2}]}, "JSON file"),
        ({"file": "config.json", "conditions": [{"a": 1}, {"a": 1}]}, "listed twice"),
        ({"file": "config.json", "conditions": [{"a": 1}, {}]}, "map config keys"),
    ]:
        with pytest.raises(PreregistrationError, match=message):
            build({"claim": "x", "sweep": sweep}, label="H1", contract=contract)
