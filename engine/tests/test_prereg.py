import pytest

from autoresearch.contract import Contract, Metric
from autoresearch.prereg import Preregistration, PreregistrationError, build, prereg_path

C = Contract(metrics=(Metric("loss", "min", 0.01), Metric("accuracy", "max", 0.005)))


def test_defaults_come_from_contract():
    p = build({"claim": "Scaling helps"}, label="H1", contract=C)
    assert p.metric == "loss"
    assert p.min_effect == 0.01
    assert p.seeds == C.discovery_seeds
    assert p.type == "improvement"


def test_can_tighten_but_not_loosen():
    assert build({"claim": "x", "min_effect": 0.05}, label="H1", contract=C).min_effect == 0.05
    with pytest.raises(PreregistrationError, match="looser"):
        build({"claim": "x", "min_effect": 0.001}, label="H1", contract=C)


@pytest.mark.parametrize(
    "fields,match",
    [
        ({"claim": ""}, "claim"),
        ({"claim": "x", "metric": "bleu"}, "choose one of"),
        ({"claim": "x", "type": "vibes"}, "type"),
        ({"claim": "x", "seeds": 1}, "seeds"),
        ({"claim": "x", "seeds": 999}, "seeds"),
        ({"claim": "x", "est_cost": -1}, "est_cost"),
    ],
)
def test_rejects(fields, match):
    with pytest.raises(PreregistrationError, match=match):
        build(fields, label="H1", contract=C)


def test_canonical_json_is_stable_and_round_trips():
    a = build({"claim": "x", "metric": "accuracy", "seeds": 8}, label="H2", contract=C)
    b = build({"seeds": 8, "metric": "accuracy", "claim": "x"}, label="H2", contract=C)
    assert a.canonical_json() == b.canonical_json()
    assert a.sha256() == b.sha256()
    assert Preregistration.from_json(a.canonical_json()) == a
    assert prereg_path("H2") == ".autoresearch/preregistrations/H2.json"


def test_deterministic_evidence_is_one_run():
    p = build({"claim": "x", "evidence": "deterministic"}, label="H1", contract=C)
    assert p.deterministic and p.seeds == 1 and p.runs_text() == "one run"
    with pytest.raises(PreregistrationError, match="seeds must be 1"):
        build({"claim": "x", "evidence": "deterministic", "seeds": 5}, label="H1", contract=C)
    with pytest.raises(PreregistrationError, match="evidence must be"):
        build({"claim": "x", "evidence": "vibes"}, label="H1", contract=C)


def test_statistical_evidence_takes_the_agents_n():
    assert build({"claim": "x", "evidence": "statistical", "seeds": 3}, label="H1", contract=C).seeds == 3
    assert build({"claim": "x", "evidence": "statistical", "seeds": 20}, label="H1", contract=C).seeds == 20
    with pytest.raises(PreregistrationError, match="between 2 and"):
        build({"claim": "x", "evidence": "statistical", "seeds": C.max_seeds + 1}, label="H1", contract=C)


def test_must_fail_is_needed_only_for_a_statistical_computation():
    check = {"kind": "computation", "measure": "pass", "config": "c.json"}
    p = build({"claim": "x", "evidence": "deterministic", "check": check}, label="H1", contract=C)
    assert "must_fail" not in p.check
    with pytest.raises(PreregistrationError, match="must_fail"):
        build({"claim": "x", "evidence": "statistical", "check": check}, label="H1", contract=C)


def test_files_locked_before_evidence_existed_hash_the_same():
    old = build({"claim": "x"}, label="H1", contract=C)
    legacy = old.canonical_json().replace('  "evidence": "statistical",\n', "")
    assert '"evidence"' not in legacy
    assert Preregistration.from_json(legacy).canonical_json() == legacy  # so its stored hash still matches
    assert not Preregistration.from_json(legacy).deterministic
