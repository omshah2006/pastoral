"""Checks the platform runs, for projects with or without a target metric.

* No target: every claim needs a comparison (a measure under treatment vs control) or a computation (pass/fail).
* A comparison runs both conditions on the same seeds and uses a paired test; a computation must pass every run.
* With no target, supported results replicate on held-back data, and every finding's code joins main.
* With a target, a check's finding is an explanation: recorded, not merged.
"""

import asyncio
import json

import numpy as np
import pytest

from autoresearch import verdicts, views
from autoresearch.agents import Move, ScriptedAgent, ScriptedHypothesis, ScriptedQuestion
from autoresearch.contract import Contract
from autoresearch.engine import Engine
from autoresearch.jobs import FunctionBackend
from autoresearch.models import FindingStatus, Status, Verdict
from autoresearch.prereg import PreregistrationError, build
from test_engine import CONTRACT

OPEN = Contract(discovery_seeds=5, seed_step=5, max_seeds=10, replication_seeds=5)
CONFIG = {"shuffle": False, "fragile": 0, "bound": 0, "broken": False}
QUESTION = "Do the representations align beyond chance?"


def config_of(read):
    """The run's config, as the skeleton's run.py finds it: the platform's run pointer, else config.json."""
    try:
        path = json.loads(read(".autoresearch/run.json"))["config"]
    except Exception:
        path = "config.json"
    return json.loads(read(path))


def world(read, seed, split):
    """alignment is 0.5 unless pairs are shuffled (then 0); 'fragile' adds 0.3 on discovery data only.
    'pass' fails on every third seed once bound > 10, and on every seed when 'broken' (a must-fail input);
    'vacuous' makes it pass no matter what."""
    cfg = config_of(read)
    noise = np.random.default_rng([seed, 0 if split == "val" else 1]).normal(0, 0.02)
    alignment = (0.0 if cfg["shuffle"] else 0.5) + noise + (0.3 if cfg["fragile"] and split == "val" else 0.0)
    passed = 0.0 if cfg["broken"] or (cfg["bound"] > 10 and seed % 3 == 0) else 1.0
    if cfg.get("vacuous"):
        passed = 1.0
    return {"alignment": alignment, "pass": passed, "loss": 1.0 + noise, "accuracy": 0.8}


@pytest.fixture
def repo(tmp_path):
    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "run.py"]}')
    (src / "config.json").write_text(json.dumps(CONFIG, indent=2) + "\n")
    return src


def compare(claim, treatment, control, *, expected, better="higher", min_effect=0.1):
    return ScriptedHypothesis(claim, None, min_effect=min_effect, expected={"alignment": expected},
                              check={"kind": "comparison", "measure": "alignment", "better": better,
                                     "config": "config.json", "treatment": treatment, "control": control})


def compute(claim, condition, *, expected=(1.0, 1.0), must_fail=None, edit=None, **kw):
    return ScriptedHypothesis(claim, edit, expected={"pass_rate": list(expected)},
                              check={"kind": "computation", "measure": "pass", "config": "config.json",
                                     "condition": condition, "must_fail": must_fail or {"broken": True}}, **kw)


def run(tmp_path, repo, hypotheses, contract=OPEN):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, hypotheses)])
    backend = FunctionBackend(world)
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=backend)
    pid = engine.create_project("open", baseline=repo, contract=contract, question=QUESTION, budget=1)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    return engine, backend, pid, agent


# -- the standard of evidence ---------------------------------------------------------------


def test_without_a_target_every_claim_needs_a_check():
    with pytest.raises(PreregistrationError, match="no target metric, so every claim needs a check"):
        build({"claim": "x improves loss"}, label="H1", contract=OPEN)


def test_a_comparison_must_say_what_would_matter_and_differ_from_its_control():
    check = {"kind": "comparison", "measure": "alignment", "better": "higher", "config": "config.json",
             "treatment": {"shuffle": False}, "control": {"shuffle": True}}
    with pytest.raises(PreregistrationError, match="needs min_effect"):
        build({"claim": "c", "check": check}, label="H1", contract=OPEN)
    with pytest.raises(PreregistrationError, match="must differ"):
        build({"claim": "c", "min_effect": 0.1, "check": check | {"control": {"shuffle": False}}}, label="H1",
              contract=OPEN)
    with pytest.raises(PreregistrationError, match="'higher' or 'lower'"):
        build({"claim": "c", "min_effect": 0.1, "check": check | {"better": "more"}}, label="H1", contract=OPEN)
    with pytest.raises(PreregistrationError, match="outside .autoresearch"):
        build({"claim": "c", "min_effect": 0.1, "check": check | {"config": ".autoresearch/x.json"}}, label="H1",
              contract=OPEN)
    with pytest.raises(PreregistrationError, match=r"expected must be \{'alignment': \[low, high\]\}"):
        build({"claim": "c", "min_effect": 0.1, "check": check, "expected": {"loss": [0, 1]}}, label="H1",
              contract=OPEN)
    p = build({"claim": "c", "min_effect": 0.1, "check": check, "expected": {"alignment": [0.4, 0.6]}},
              label="H1", contract=OPEN)
    assert (p.kind, p.metric, p.type, p.min_effect) == ("comparison", "alignment", "explanation", 0.1)
    assert '"check"' in p.canonical_json()


def test_the_standard_of_evidence_decides_which_checks_count():
    strict = Contract(checks=("comparison",))
    with pytest.raises(PreregistrationError, match="doesn't accept computation checks; it accepts: comparison"):
        build({"claim": "c", "check": {"kind": "computation"}}, label="H1", contract=strict)
    with pytest.raises(ValueError, match="an improvement check needs a target metric"):
        Contract(checks=("improvement",))
    computation = {"kind": "computation", "config": "experiments/H1.json", "must_fail": {"planted": True}}
    p = build({"claim": "c", "check": computation}, label="H1", contract=OPEN)
    assert p.check == computation | {"measure": "pass"} and p.expected == {}


def test_a_computation_must_name_its_config_and_where_it_has_to_fail():
    with pytest.raises(PreregistrationError, match="check.config must be a JSON file"):
        build({"claim": "c", "check": {"kind": "computation", "must_fail": {"x": 1}}}, label="H1", contract=OPEN)
    with pytest.raises(PreregistrationError, match="needs must_fail"):
        build({"claim": "c", "check": {"kind": "computation", "config": "a.json"}}, label="H1", contract=OPEN)
    with pytest.raises(PreregistrationError, match="must_fail must differ"):
        build({"claim": "c", "check": {"kind": "computation", "config": "a.json", "condition": {"x": 1},
                                       "must_fail": {"x": 1}}}, label="H1", contract=OPEN)


def test_invalidates_names_findings_and_stays_out_of_old_hashes():
    with pytest.raises(PreregistrationError, match="invalidates must list finding labels"):
        build({"claim": "c", "invalidates": ["H3"]}, label="H1", contract=CONTRACT)
    p = build({"claim": "x improves loss", "invalidates": ["F6", "F2", "F6"]}, label="H1", contract=CONTRACT)
    assert p.invalidates == ["F2", "F6"] and '"invalidates"' in p.canonical_json()
    assert '"invalidates"' not in build({"claim": "x improves loss"}, label="H1", contract=CONTRACT).canonical_json()


def test_an_improvement_check_keeps_its_old_file_and_hash():
    p = build({"claim": "x improves loss"}, label="H1", contract=CONTRACT)
    assert p.check is None and '"check"' not in p.canonical_json()


# -- verdicts -----------------------------------------------------------------------------------


def test_a_comparison_is_a_paired_test_on_shared_seeds():
    t = [0.51, 0.49, 0.52, 0.50, 0.48]
    c = [0.01, -0.02, 0.03, 0.00, -0.01]
    r = verdicts.evaluate_comparison(OPEN, "alignment", "higher", 0.1, {"alignment": t}, {"alignment": c})
    assert r.verdict == Verdict.SUPPORTED and r.primary.effect == pytest.approx(0.498)
    assert r.reason.startswith("difference 0.498")
    lower = verdicts.evaluate_comparison(OPEN, "alignment", "lower", 0.1, {"alignment": t}, {"alignment": c})
    assert lower.verdict == Verdict.REFUTED  # the claim said lower; it was confidently higher


def test_a_computation_must_pass_every_run():
    ok = verdicts.evaluate_computation(OPEN, "pass", {"pass": [1, 1, 1]})
    assert ok.verdict == Verdict.SUPPORTED and ok.reason == "all 3 runs passed the check"
    bad = verdicts.evaluate_computation(OPEN, "pass", {"pass": [1, 0, 1]})
    assert bad.verdict == Verdict.REFUTED and bad.reason == "1 of 3 runs failed the check"
    with pytest.raises(ValueError, match="0 \\(fail\\) or 1 \\(pass\\)"):
        verdicts.evaluate_computation(OPEN, "pass", {"pass": [1, 0.5]})


def test_a_computation_that_passes_where_it_must_fail_is_refuted():
    ok = verdicts.evaluate_computation(OPEN, "pass", {"pass": [1, 1, 1]}, must_fail={"pass": [0, 0, 0]})
    assert ok.verdict == Verdict.SUPPORTED
    vacuous = verdicts.evaluate_computation(OPEN, "pass", {"pass": [1, 1, 1]}, must_fail={"pass": [0, 1, 0]})
    assert vacuous.verdict == Verdict.REFUTED
    assert vacuous.reason == "the check passed on 1 of 3 runs where it must fail, so it can't tell the claim from its negation"


# -- an open-ended project, end to end ------------------------------------------------------------


def test_an_open_ended_project_finds_replicates_on_held_back_data_and_builds_main(tmp_path, repo):
    fragile = compare("The fragile setting raises alignment", {"fragile": 1}, {"fragile": 0}, expected=[0.2, 0.4])
    fragile.moves = [Move("refine", plan=compare("The fragile setting raises alignment", {"fragile": 1},
                                                 {"fragile": 0}, expected=[0.2, 0.4]))]
    engine, backend, pid, agent = run(tmp_path, repo, [
        compare("Alignment is higher for true pairs than for shuffled pairs", {"shuffle": False},
                {"shuffle": True}, expected=[0.4, 0.6]),
        fragile,
        compute("The bound of 5 always holds", {"bound": 5}),
        compute("The bound of 20 always holds", {"bound": 20}, expected=(0.0, 0.2)),
    ])
    store = engine.store
    h1, h2, h3, h4 = (store.node_by_label(pid, f"H{i}") for i in range(1, 5))

    # H1: true pairs beat the shuffled control in its first pre-registered test, which counts on its own; its code
    # joined main.
    assert h1.status == Status.MERGED
    f1 = store.findings(pid)[0]
    assert (f1.metric, f1.type, f1.status) == ("alignment", "explanation", FindingStatus.ESTABLISHED)
    assert f1.effect == pytest.approx(0.5, abs=0.05) and f1.merge_commit is not None
    provenance = json.loads(f1.provenance)
    assert provenance["confirmation"] is None and provenance["replication"] is None
    assert provenance["discovery"]["check"]["kind"] == "comparison" and "first pre-registered trial" in h1.reason
    assert store.current_version(pid) >= 1  # main holds the findings' code
    assert store.versions(pid)[1]["val"] is None  # no target metric, so versions aren't scored

    # H2 worked on discovery data only. It was refined over two trials, so it had to hold up on held-back data, and
    # didn't.
    assert json.loads(h2.discovery)["verdict"] == "supported" and h2.trial == 2
    assert h2.status == Status.CLOSED and "failed replication" in h2.reason

    # H3 passed every run; H4 failed some runs, and that was a confirmed surprise only if predicted otherwise.
    assert h3.status == Status.MERGED
    assert json.loads(h4.discovery)["verdict"] == "refuted"

    # The replication used held-back data and fresh seeds; discovery runs never saw it.
    held_back = [spec for spec in backend.specs if spec.splits == ("test",)]
    assert held_back and all(min(spec.seeds) >= 10000 for spec in held_back)
    assert all(spec.splits in (("val",), ("test",)) for spec in backend.specs)

    detail = views.node_detail(store, pid, "H1")
    assert detail["check"]["kind"] == "comparison"
    assert detail["results"]["compared_with"] == "control"
    assert set(detail["results"]["treatment"]) >= {"alignment"}
    state = views.project_state(store, pid)
    assert state["project"]["contract"]["has_target"] is False
    assert state["project"]["contract"]["checks"] == ["comparison", "computation", "proof"]


def test_a_check_whose_condition_names_a_missing_key_is_closed(tmp_path, repo):
    engine, _, pid, _ = run(tmp_path, repo, [
        compare("Alignment changes with depth", {"depth": 2}, {"depth": 1}, expected=[0.0, 0.1]),
    ])
    h1 = engine.store.node_by_label(pid, "H1")
    assert h1.status == Status.CLOSED
    assert h1.reason == "the treatment condition sets 'depth', which config.json doesn't have"


def test_with_a_target_a_checks_finding_is_recorded_not_merged(tmp_path, repo):
    engine, _, pid, _ = run(tmp_path, repo, [
        compare("Alignment is higher for true pairs than for shuffled pairs", {"shuffle": False},
                {"shuffle": True}, expected=[0.4, 0.6]),
    ], contract=CONTRACT)
    f1 = engine.store.findings(pid)[0]
    assert f1.merge_commit is None and engine.store.current_version(pid) == 0
    assert json.loads(f1.provenance)["replication_split"] is None


def test_a_doubt_reruns_a_check_on_held_back_data(tmp_path, repo):
    engine, backend, pid, _ = run(tmp_path, repo, [
        compare("Alignment is higher for true pairs than for shuffled pairs", {"shuffle": False},
                {"shuffle": True}, expected=[0.4, 0.6]),
    ])
    engine.doubt(pid, "F1")
    asyncio.run(engine.run(pid, restart=False))
    doubts = engine.store.doubts(engine.store.findings(pid)[0].id)
    assert [d["verdict"] for d in doubts] == ["supported"]
    assert engine.store.findings(pid)[0].status == FindingStatus.ESTABLISHED
