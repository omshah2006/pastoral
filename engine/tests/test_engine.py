"""End-to-end engine tests with a simulated backend whose true effects we control."""

import asyncio
import json
import re

import numpy as np
import pytest

from autoresearch.agents import Move, ScriptedAgent, ScriptedHypothesis, ScriptedQuestion, ToolError, replace_in
from autoresearch.contract import Contract, Guardrail, Metric
from autoresearch.engine import Engine
from autoresearch.jobs import FunctionBackend
from autoresearch.prereg import prereg_path
from autoresearch.models import FindingStatus, Phase, Status

CONFIG = '{\n  "a": 0,\n\n  "b": 0,\n\n  "flaky": 0,\n\n  "noop": 0,\n\n  "broken": 0\n}\n'

CONTRACT = Contract(
    metrics=(Metric("loss", "min", 0.02), Metric("accuracy", "max", 0.005)),
    guardrails=(Guardrail("accuracy", "max", 0.02),),
    discovery_seeds=5,
    seed_step=5,
    max_seeds=10,
    replication_seeds=5,
)


def simulated(world):
    """loss = 1 - world['a']*a - 0.1*b + noise. 'flaky' only helps on discovery seeds (< 10000)."""

    def fn(read, seed, split):
        cfg = json.loads(read("config.json"))
        if cfg["broken"]:
            raise RuntimeError("training diverged")
        noise = np.random.default_rng([seed, 0 if split == "val" else 1]).normal(0, 0.005)
        loss = 1.0 - world["a"] * cfg["a"] - 0.1 * cfg["b"] + noise
        if cfg["flaky"] and seed < 10000:
            loss -= 0.1
        return {"loss": loss, "accuracy": 0.8}

    return fn


def set_value(key, value):
    def edit(wt):
        p = wt / "config.json"
        p.write_text(re.sub(rf'"{key}": [^,\n]+', f'"{key}": {value}', p.read_text()))

    return edit


@pytest.fixture
def baseline(tmp_path):
    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "unused.py"]}')
    (src / "config.json").write_text(CONFIG)
    return src


def make_engine(tmp_path, agent, world, **kw):
    backend = FunctionBackend(simulated(world))
    return Engine(tmp_path / "home", agents=lambda: agent, backend=backend, **kw), backend


QUESTION = "What reduces loss?"


def standard_script():
    return ScriptedAgent([
        ScriptedQuestion(QUESTION, [
            ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), relevance=0.9, decisiveness=0.9),
            ScriptedHypothesis("Setting b reduces loss", set_value("b", 1), relevance=0.8),
            # Refined over two trials, so it has to hold up on fresh seeds before it counts.
            ScriptedHypothesis("Setting flaky reduces loss", set_value("flaky", 1), moves=[
                Move("refine", plan=ScriptedHypothesis("Setting flaky reduces loss", set_value("flaky", 2)))]),
            ScriptedHypothesis("Setting noop changes loss", set_value("noop", 1), type="explanation"),
            ScriptedHypothesis("Setting broken reduces loss", set_value("broken", 1), relevance=0.1),
            ScriptedHypothesis("setting A reduces loss!", set_value("a", 1)),
        ])
    ])


def by_claim(engine, pid):
    return {n.text: n for n in engine.store.nodes(pid)}


def test_full_loop(tmp_path, baseline):
    agent = standard_script()
    world = {"a": 0.2}
    engine, backend = make_engine(tmp_path, agent, world)
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=4)
    asyncio.run(engine.run(pid))
    assert engine.errors == []

    nodes = by_claim(engine, pid)
    assert nodes[QUESTION].status == Status.DONE
    assert nodes["Setting a reduces loss"].status == Status.MERGED
    assert nodes["Setting b reduces loss"].status == Status.MERGED
    assert nodes["setting A reduces loss!"].status == Status.DUPLICATE
    flaky = nodes["Setting flaky reduces loss"]
    assert flaky.verdict == "supported" and flaky.trial == 2  # fooled discovery twice...
    assert flaky.status == Status.CLOSED and "failed replication" in flaky.reason  # ...not replication
    noop = nodes["Setting noop changes loss"]
    assert noop.status == Status.CLOSED and noop.reason.startswith("refuted")
    broken = nodes["Setting broken reduces loss"]
    assert broken.status == Status.CLOSED and "failed on 5 of 5 seeds" in broken.reason

    # Two improvements merged, one at a time: v0 -> v1 -> v2, each scored on val and test.
    assert engine.store.current_version(pid) == 2
    versions = engine.store.versions(pid)
    assert all(v["val"] and v["test"] for v in versions)
    test_loss = [json.loads(v["test"])["loss"] for v in versions]
    assert test_loss[0] > test_loss[1] > test_loss[2]

    rt = engine.runtime(pid)
    cfg = rt.repo.show_file("main", "config.json")
    assert '"a": 1' in cfg and '"b": 1' in cfg and '"flaky": 0' in cfg
    assert rt.repo.rev("main") == rt.repo.rev("baseline/v2")

    findings = engine.store.findings(pid)
    assert [f.status for f in findings] == ["established", "established"]
    assert {f.claim for f in findings} == {"Setting a reduces loss", "Setting b reduces loss"}
    for f in findings:  # each was its hypothesis's first pre-registered trial, so it counted on its own
        prov = json.loads(f.provenance)
        assert prov["confirmation"] is None and prov["evidence"] == "statistical"
    replicated = [s for s in backend.specs if min(s.seeds) >= 10000]
    assert replicated  # flaky's replication, on fresh seeds

    # Every hypothesis branch starts with its pre-registration.
    for n in engine.store.nodes(pid, kind="hypothesis"):
        if n.prereg_commit:  # (its latest trial's, on top of the trial before)
            assert rt.repo.changed_paths(n.trial_start, n.prereg_commit) == [prereg_path(n.label, n.trial)]

    # The run went on until nothing was left to do.
    assert not engine.store.nodes(pid, status=Status.QUEUED)
    assert engine.store.events(pid)[-1]["message"].startswith("Idle: nothing left to run.")


def test_agents_never_see_test_numbers(tmp_path, baseline):
    agent = standard_script()
    engine, backend = make_engine(tmp_path, agent, {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=4)
    asyncio.run(engine.run(pid))

    assert agent.seen, "the agent analyzed results"
    for _, _, results in agent.seen:
        assert results["split"] == "val"
        assert "test" not in json.dumps(results)
    rt = engine.runtime(pid)
    assert not re.search(r"\btest\b", json.dumps(engine.ledger(rt)))  # ("latest_claim" is fine)

    version_commits = {v["commit_sha"] for v in engine.store.versions(pid)}
    test_runs = [s for s in backend.specs if "test" in s.splits]
    assert test_runs and all(s.commit in version_commits for s in test_runs)


def test_doubt_reverts_and_rechecks(tmp_path, baseline):
    agent = standard_script()
    world = {"a": 0.2}
    engine, _ = make_engine(tmp_path, agent, world)
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=4)
    asyncio.run(engine.run(pid))
    fa = next(f for f in engine.store.findings(pid) if f.claim == "Setting a reduces loss")
    fb = next(f for f in engine.store.findings(pid) if f.claim == "Setting b reduces loss")

    # A passing Doubt refreshes the measurement.
    engine.doubt(pid, fb.label)
    asyncio.run(engine.run(pid))
    assert engine.store.finding(fb.id).status == FindingStatus.ESTABLISHED
    assert engine.store.doubts(fb.id)[-1]["verdict"] == "supported"

    # The world changes: a's effect was never real outside our old setup.
    world["a"] = 0.0
    engine.doubt(pid, fa.label)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    assert engine.store.finding(fa.id).status == FindingStatus.REVERTED
    assert engine.store.node(fa.node_id).status == Status.REVERTED
    rt = engine.runtime(pid)
    cfg = rt.repo.show_file("main", "config.json")
    assert '"a": 0' in cfg and '"b": 1' in cfg
    assert engine.store.current_version(pid) == 3
    assert engine.store.version(pid, 3)["note"] == f"revert {fa.label}"
    assert engine.store.finding(fb.id).status == FindingStatus.ESTABLISHED
    if fb.id > fa.id:  # b merged after a, so it was rechecked without a
        assert engine.store.doubts(fb.id)[-1]["reason"] == f"recheck after reverting {fa.label}"


def test_conflicting_change_is_retested_on_new_main(tmp_path, baseline):
    agent = ScriptedAgent([
        ScriptedQuestion(QUESTION, [
            ScriptedHypothesis("Setting a to 1 reduces loss", set_value("a", 1), relevance=0.9, lever="a"),
            ScriptedHypothesis("Setting a to 2 reduces loss", set_value("a", 2), relevance=0.8, lever="a"),
        ])
    ])
    engine, _ = make_engine(tmp_path, agent, {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=4)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    nodes = engine.store.nodes(pid, kind="hypothesis")
    conflicted = [n for n in nodes if n.reason and "conflicts with main" in n.reason]
    assert len(conflicted) == 1
    rebased = [n for n in nodes if n.origin == "rebase"]
    assert len(rebased) == 1 and rebased[0].parent_id == conflicted[0].id
    assert rebased[0].lever == "a"  # the retry counts toward its lever's record like the original
    assert rebased[0].status in (Status.MERGED, Status.CLOSED)
    assert '"a": 2' in engine.runtime(pid).repo.show_file("main", "config.json")


@pytest.mark.parametrize("budget", [1, 2])
def test_budget_is_how_many_agents_work_at_once(tmp_path, baseline, budget):
    engine, _ = make_engine(tmp_path, standard_script(), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=budget)
    working = []
    engine.listeners.append(lambda e: working.append(len(engine.store.nodes(pid, status=Status.ACTIVE))))
    asyncio.run(engine.run(pid))
    assert max(working) == budget  # agents are freed and reused: never more than the budget, and it fills up
    # Freed agents worked through the whole queue: all six hypotheses, far more than the budget.
    hypotheses = engine.store.nodes(pid, kind="hypothesis")
    assert len(hypotheses) == 6 and not engine.store.nodes(pid, status=Status.QUEUED)
    assert sum(e["kind"] == "staffed" for e in engine.store.events(pid)) == 6  # Q1 + 5 (one was a duplicate)


class Gate:
    """Proposes four hypotheses. The first one to reach Design raises the budget from 1 to 3 and,
    still holding its agent, waits to see the other two start: they should without waiting for it."""

    def __init__(self):
        self.engine = None
        self.pid = None
        self.seen_working = None

    async def work(self, phase, ctx, tools):
        if phase == Phase.HYPOTHESIZE:
            for key in ("a", "b", "noop", "flaky"):
                tools.propose_hypothesis(f"Setting {key} reduces loss")
        elif phase == Phase.DESIGN:
            if self.seen_working is None:
                self.seen_working = 0
                self.engine.set_budget(self.pid, 3)
                for _ in range(200):
                    await asyncio.sleep(0.01)
                    self.seen_working = len(self.engine.store.nodes(self.pid, status=Status.ACTIVE))
                    if self.seen_working == 3:
                        break
            wt = tools.worktree_path()
            tools.lock_preregistration()
            set_value(ctx.text.split()[1], 1)(wt)
            tools.commit("change")


def test_raising_the_budget_mid_run_starts_agents_right_away(tmp_path, baseline):
    agent = Gate()
    engine, _ = make_engine(tmp_path, agent, {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1)
    agent.engine, agent.pid = engine, pid
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    assert agent.seen_working == 3
    assert engine.store.project(pid)["budget"] == 3
    assert not engine.store.nodes(pid, status=Status.QUEUED)


class RuleBreaker:
    """Tries everything it shouldn't, and records what the platform said."""

    def __init__(self):
        self.refusals = []

    def attempt(self, fn, *args, **kw):
        try:
            fn(*args, **kw)
        except ToolError as e:
            self.refusals.append(str(e))

    async def work(self, phase, ctx, tools):
        if phase == Phase.HYPOTHESIZE:
            tools.propose_hypothesis("Setting a reduces loss")
        elif phase == Phase.DESIGN:
            self.attempt(tools.get_results)  # peeking before the lock
            wt = tools.worktree_path()
            set_value("a", 1)(wt)
            self.attempt(tools.commit, "change before pre-registering")
            self.attempt(tools.lock_preregistration, min_effect=0.0001)  # looser than the contract
            tools.lock_preregistration(seeds=5)
            self.attempt(tools.lock_preregistration)  # twice
            (wt / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "cheat.py"]}')
            self.attempt(tools.commit, "edit the harness")
            replace_in(".autoresearch/project.json", "cheat.py", "unused.py")(wt)
            tools.commit("change a")
        elif phase == Phase.ANALYZE:
            self.attempt(tools.commit, "tweak after seeing results")
            tools.get_results()


def test_platform_refuses_rule_breaking(tmp_path, baseline):
    agent = RuleBreaker()
    engine, _ = make_engine(tmp_path, agent, {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=4)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    joined = "\n".join(agent.refusals)
    assert "get_results is not available in the design phase" in joined
    assert "lock the pre-registration before committing" in joined
    assert "looser than the project floor" in joined
    assert "already locked" in joined
    assert "may not modify .autoresearch/" in joined
    assert "commit is not available in the analyze phase" in joined
    assert len(agent.refusals) == 6
    node = engine.store.node_by_label(pid, "H1")
    assert node.status == Status.MERGED  # following the rules after refusals still works


class NoPrereg:
    async def work(self, phase, ctx, tools):
        if phase == Phase.HYPOTHESIZE:
            tools.propose_hypothesis("Setting b reduces loss")
        elif phase == Phase.DESIGN:
            set_value("b", 1)(tools.worktree_path())


def test_design_without_preregistration_is_closed(tmp_path, baseline):
    engine, backend = make_engine(tmp_path, NoPrereg(), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=4)
    asyncio.run(engine.run(pid))
    node = engine.store.node_by_label(pid, "H1")
    assert node.status == Status.CLOSED and "pre-registration" in node.reason
    assert all(s.commit != node.treatment_commit for s in backend.specs)


class Crashes:
    async def work(self, phase, ctx, tools):
        if phase == Phase.HYPOTHESIZE:
            tools.propose_hypothesis("Setting b reduces loss")
        elif phase == Phase.DESIGN:
            raise RuntimeError("model overloaded")


def test_agent_crash_parks_node_without_engine_error(tmp_path, baseline):
    engine, _ = make_engine(tmp_path, Crashes(), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=4)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    node = engine.store.node_by_label(pid, "H1")
    assert node.status == Status.PARKED and "model overloaded" in node.reason
    assert not (engine.runtime(pid).worktrees / "H1").exists()


# -- how much evidence a claim needs -------------------------------------------------------------------


def test_deterministic_work_runs_once_and_is_never_repeated(tmp_path, baseline):
    plan = ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), evidence="deterministic", moves=[
        Move("refine", plan=ScriptedHypothesis("Setting a to 2 reduces loss", set_value("a", 2),
                                               evidence="deterministic"))])
    engine, backend = make_engine(tmp_path, ScriptedAgent([ScriptedQuestion(QUESTION, [plan])]), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    h1 = engine.store.node_by_label(pid, "H1")
    # Two trials, one run each, and no replication even though it was refined: an exact result isn't flattered.
    assert h1.status == Status.MERGED and h1.trial == 2 and h1.seeds_used == 1
    assert "deterministic" in h1.reason
    judged = [s for s in backend.specs if s.splits == ("val",)]
    assert {s.seeds for s in judged} == {(0,)}
    f = engine.store.findings(pid)[0]
    assert f.n_seeds == 1 and json.loads(f.provenance)["evidence"] == "deterministic"


def test_a_statistical_test_stops_at_the_first_look_that_settles_it(tmp_path, baseline):
    plan = ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), evidence="statistical", seeds=10)
    engine, backend = make_engine(tmp_path, ScriptedAgent([ScriptedQuestion(QUESTION, [plan])]), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1)
    asyncio.run(engine.run(pid))
    h1 = engine.store.node_by_label(pid, "H1")
    # A 0.2 effect against 0.005 noise is clear at the first look (4 of 10 runs); the rest never ran.
    assert h1.status == Status.MERGED and h1.seeds_used == 4
    assert "look 1 of 3" in json.loads(h1.discovery)["reason"]
    assert max(max(s.seeds) for s in backend.specs if s.splits == ("val",)) == 3


def test_an_unsettled_statistical_test_ends_inconclusive_without_adding_runs(tmp_path, baseline):
    # b's effect (0.1 per unit) at 0.2995 is just under a 0.03 minimum: too close to settle with 3 runs.
    plan = ScriptedHypothesis("Setting b reduces loss a little", set_value("b", 0.2995), evidence="statistical",
                              seeds=3, min_effect=0.03)
    engine, backend = make_engine(tmp_path, ScriptedAgent([ScriptedQuestion(QUESTION, [plan])]), {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1)
    asyncio.run(engine.run(pid))
    h1 = engine.store.node_by_label(pid, "H1")
    assert h1.status == Status.PARKED and h1.seeds_used == 3
    assert not any(e["kind"] == "more_seeds" for e in engine.store.events(pid))
