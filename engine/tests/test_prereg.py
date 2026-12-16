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
