import math

import numpy as np
import pytest
from scipy import stats

from autoresearch.contract import Contract, Guardrail, Metric
from autoresearch.models import Verdict
from autoresearch.verdicts import decide, evaluate, evaluate_computation, looks, welch

LOSS = Metric("loss", "min", 0.01)
ACC = Metric("accuracy", "max", 0.005)


def contract(**kw):
    return Contract(metrics=(LOSS, ACC), **kw)


def test_welch_matches_scipy():
    rng = np.random.default_rng(0)
    for _ in range(50):
        t = rng.normal(1.0, rng.uniform(0.1, 2), size=rng.integers(2, 15))
        b = rng.normal(1.2, rng.uniform(0.1, 2), size=rng.integers(2, 15))
        cmp = welch(t, b, metric="loss", direction="min")
        ref = stats.ttest_ind(t, b, equal_var=False)
        assert cmp.p_value == pytest.approx(ref.pvalue, rel=1e-9)
        assert cmp.effect == pytest.approx(b.mean() - t.mean())


def test_welch_confidence_interval_matches_scipy():
    rng = np.random.default_rng(1)
    t, b = rng.normal(0, 1, 7), rng.normal(0.5, 2, 9)
    cmp = welch(t, b, metric="accuracy", direction="max", ci_level=0.90)
    ref = stats.ttest_ind(t, b, equal_var=False).confidence_interval(confidence_level=0.90)
    assert cmp.ci_low == pytest.approx(ref.low)
    assert cmp.ci_high == pytest.approx(ref.high)
    assert cmp.ci_low < cmp.effect < cmp.ci_high


def test_direction_sign():
    lower_is_better = welch([1.0, 1.1], [2.0, 2.1], metric="loss", direction="min")
    higher_is_better = welch([1.0, 1.1], [2.0, 2.1], metric="accuracy", direction="max")
    assert lower_is_better.effect == pytest.approx(1.0)
    assert higher_is_better.effect == pytest.approx(-1.0)


def test_needs_two_values_per_arm():
    with pytest.raises(ValueError):
        welch([1.0], [1.0, 2.0], metric="loss", direction="min")


def test_supported():
    c = contract()
    t = {"loss": [0.50, 0.51, 0.49, 0.50, 0.505], "accuracy": [0.9] * 5}
    b = {"loss": [0.60, 0.61, 0.59, 0.60, 0.605], "accuracy": [0.9] * 5}
    r = evaluate(c, "loss", 0.01, t, b)
    assert r.verdict == Verdict.SUPPORTED
    assert r.primary.effect == pytest.approx(0.1)


def test_real_but_too_small_effect_is_refuted():
    c = contract()
    base = np.array([0.600, 0.601, 0.599, 0.600, 0.6005])
    r = evaluate(c, "loss", 0.01, {"loss": base - 0.002}, {"loss": base})
    assert r.primary.p_value < 0.05  # statistically real...
    assert r.verdict == Verdict.REFUTED  # ...but below the minimum effect
    assert "inside" in r.reason


def test_confidently_worse_is_refuted():
    c = contract()
    base = np.array([0.600, 0.601, 0.599, 0.600, 0.6005])
    r = evaluate(c, "loss", 0.01, {"loss": base + 0.2}, {"loss": base})
    assert r.verdict == Verdict.REFUTED
    assert "worse" in r.reason


def test_noisy_is_inconclusive():
    c = contract()
    rng = np.random.default_rng(3)
    t = 0.58 + rng.normal(0, 0.05, 5)
    b = 0.60 + rng.normal(0, 0.05, 5)
    r = evaluate(c, "loss", 0.01, {"loss": t}, {"loss": b})
    assert r.verdict == Verdict.INCONCLUSIVE


def test_deterministic_runs():
    same = welch([0.5, 0.5, 0.5], [0.5, 0.5, 0.5], metric="loss", direction="min")
    assert same.p_value == 1.0 and same.ci_low == same.ci_high == 0.0
    assert decide(same, 0.01, 0.05)[0] == Verdict.REFUTED
    diff = welch([0.4, 0.4], [0.5, 0.5], metric="loss", direction="min")
    assert diff.p_value == 0.0
    assert decide(diff, 0.01, 0.05)[0] == Verdict.SUPPORTED


def test_min_effect_cannot_be_looser_than_contract():
    with pytest.raises(ValueError):
        evaluate(contract(), "loss", 0.001, {"loss": [1, 2]}, {"loss": [1, 2]})


def test_guardrail_turns_support_into_refutation():
    c = contract(guardrails=(Guardrail("accuracy", "max", 0.02),))
    t = {"loss": [0.50, 0.51, 0.49], "accuracy": [0.80, 0.80, 0.80]}
    b = {"loss": [0.60, 0.61, 0.59], "accuracy": [0.90, 0.90, 0.90]}
    r = evaluate(c, "loss", 0.01, t, b)
    assert r.verdict == Verdict.REFUTED
    assert "guardrail" in r.reason
    assert r.guardrails[0].regression == pytest.approx(0.1 / 0.9)


def test_missing_guardrail_metric_fails_closed():
    c = contract(guardrails=(Guardrail("throughput", "max", 0.1),))
    t = {"loss": [0.50, 0.51, 0.49]}
    b = {"loss": [0.60, 0.61, 0.59]}
    r = evaluate(c, "loss", 0.01, t, b)
    assert r.verdict == Verdict.REFUTED
    assert "not reported" in r.reason


def test_false_positive_rate_and_replication():
    """The design's argument in numbers: with no true effect, a single pass is
    supported about alpha/2 of the time (one direction counts), and requiring an
    independent replication drives that toward (alpha/2)^2."""
    c = Contract(metrics=(Metric("loss", "min", 0.0),))
    rng = np.random.default_rng(42)
    trials, single, both = 4000, 0, 0
    for _ in range(trials):
        first = evaluate(c, "loss", 0.0, {"loss": rng.normal(0, 1, 5)}, {"loss": rng.normal(0, 1, 5)})
        if first.verdict == Verdict.SUPPORTED:
            single += 1
            again = evaluate(c, "loss", 0.0, {"loss": rng.normal(0, 1, 5)}, {"loss": rng.normal(0, 1, 5)})
            both += again.verdict == Verdict.SUPPORTED
    assert single / trials == pytest.approx(0.025, abs=0.01)
    assert both / trials < 0.003
    assert not math.isnan(single)


# -- deterministic evidence and sequential looks -------------------------------------------------------


def test_one_deterministic_run_is_judged_by_the_criterion_alone():
    c = Contract(metrics=(Metric("loss", "min", 0.01),))
    assert evaluate(c, "loss", 0.01, {"loss": [0.80]}, {"loss": [0.85]}, deterministic=True).verdict == Verdict.SUPPORTED
    r = evaluate(c, "loss", 0.01, {"loss": [0.845]}, {"loss": [0.85]}, deterministic=True)
    assert r.verdict == Verdict.REFUTED and "one deterministic run" in r.reason
    with pytest.raises(ValueError, match="isn't deterministic"):  # repeated runs that differ
        evaluate(c, "loss", 0.01, {"loss": [0.80, 0.81]}, {"loss": [0.85]}, deterministic=True)
    one = evaluate_computation(c, "pass", {"pass": [1.0]}, deterministic=True)
    assert one.verdict == Verdict.SUPPORTED
    assert evaluate_computation(c, "pass", {"pass": [0.0]}, deterministic=True).verdict == Verdict.REFUTED
    with pytest.raises(ValueError, match="at least 2 runs"):
        evaluate_computation(c, "pass", {"pass": [1.0]})


def test_looks_spend_alpha_across_the_test():
    assert [(lk.n, lk.alpha, lk.ci_level) for lk in looks(5, 0.05, 0.9)] == [(5, 0.05, 0.9)]  # small: one look
    plan = looks(20, 0.05, 0.9)
    assert [lk.n for lk in plan] == [5, 10, 15, 20] and plan[-1].final
    assert [lk.alpha for lk in plan] == sorted(lk.alpha for lk in plan)  # early looks need much stronger evidence
    assert plan[0].alpha < 0.001 and plan[-1].alpha == pytest.approx(0.041, abs=0.002)
    assert plan[0].ci_level > 0.99 and plan[-1].ci_level == 0.9  # and so does refuting early
    assert looks(20, 0.05, 0.9) == plan  # the same n gives the same plan


def test_a_sequential_test_keeps_the_false_positive_rate():
    """With no true effect, stopping at whichever look first crosses its boundary is supported no more often than
    a single test at alpha (one direction counts, so about alpha/2)."""
    c = Contract(metrics=(Metric("loss", "min", 0.0),))
    plan = looks(20, c.alpha, c.ci_level)
    rng = np.random.default_rng(7)
    trials, supported, early = 3000, 0, 0
    for _ in range(trials):
        t, b = rng.normal(0, 1, 20), rng.normal(0, 1, 20)
        for lk in plan:
            r = evaluate(c, "loss", 0.0, {"loss": t[:lk.n]}, {"loss": b[:lk.n]}, look=lk)
            if r.verdict != Verdict.INCONCLUSIVE or lk.final:
                break
        supported += r.verdict == Verdict.SUPPORTED
        early += r.verdict == Verdict.SUPPORTED and not lk.final
    assert supported / trials < 0.03
    assert early < supported


def test_a_clear_effect_stops_at_the_first_look():
    c = Contract(metrics=(Metric("loss", "min", 0.01),))
    rng = np.random.default_rng(1)
    first = looks(20, c.alpha, c.ci_level)[0]
    t, b = rng.normal(0.5, 0.005, first.n), rng.normal(0.6, 0.005, first.n)
    assert evaluate(c, "loss", 0.01, {"loss": t}, {"loss": b}, look=first).verdict == Verdict.SUPPORTED
