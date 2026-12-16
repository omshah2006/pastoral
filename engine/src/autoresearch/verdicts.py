"""Verdicts are computed here, by code, never by an agent.

For a pre-registered metric with minimum effect d (in the metric's units):

* Supported:    the improvement is >= d and Welch's t-test gives p < alpha.
* Refuted:      the upper end of the confidence interval for the improvement
                is below d. We are confident the effect is too small to matter
                (including the case where the change made things worse).
* Inconclusive: neither. The engine adds seed rounds up to the contract's maximum.

"Improvement" is signed so that positive is always better: baseline minus
treatment for lower-is-better metrics, treatment minus baseline otherwise.
A supported result that breaks a guardrail is refuted.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

import numpy as np
from scipy import stats

from .contract import Contract, Guardrail
from .models import Verdict


@dataclass(frozen=True)
class Comparison:
    metric: str
    direction: str
    n_treatment: int
    n_baseline: int
    mean_treatment: float
    mean_baseline: float
    effect: float  # improvement; positive is better
    se: float
    df: float
    p_value: float  # two-sided Welch t-test
    ci_level: float
    ci_low: float
    ci_high: float


def welch(
    treatment: Sequence[float],
    baseline: Sequence[float],
    *,
    metric: str,
    direction: str,
    ci_level: float = 0.90,
) -> Comparison:
    """Welch's unequal-variance t-test and confidence interval for the improvement."""
    t = np.asarray(treatment, dtype=float)
    b = np.asarray(baseline, dtype=float)
    if t.size < 2 or b.size < 2:
        raise ValueError("Welch's t-test needs at least 2 values per arm")
    if not (np.all(np.isfinite(t)) and np.all(np.isfinite(b))):
        raise ValueError("metric values must be finite")

    mean_t, mean_b = float(t.mean()), float(b.mean())
    effect = (mean_b - mean_t) if direction == "min" else (mean_t - mean_b)
    var_t = float(t.var(ddof=1)) / t.size
    var_b = float(b.var(ddof=1)) / b.size
    se = math.sqrt(var_t + var_b)

    common = dict(
        metric=metric,
        direction=direction,
        n_treatment=int(t.size),
        n_baseline=int(b.size),
        mean_treatment=mean_t,
        mean_baseline=mean_b,
        effect=effect,
        ci_level=ci_level,
    )
    if se == 0.0:
        # Both arms are deterministic. The difference is known exactly.
        return Comparison(
            se=0.0,
            df=math.inf,
            p_value=1.0 if effect == 0.0 else 0.0,
            ci_low=effect,
            ci_high=effect,
            **common,
        )

    df = (var_t + var_b) ** 2 / (var_t**2 / (t.size - 1) + var_b**2 / (b.size - 1))
    p_value = float(2.0 * stats.t.sf(abs(effect / se), df))
    q = float(stats.t.ppf(0.5 + ci_level / 2.0, df))
    return Comparison(
        se=se,
        df=float(df),
        p_value=p_value,
        ci_low=effect - q * se,
        ci_high=effect + q * se,
        **common,
    )


def decide(cmp: Comparison, min_effect: float, alpha: float) -> tuple[Verdict, str]:
    """Apply the verdict rule to one comparison."""
    if cmp.effect >= min_effect and cmp.p_value < alpha:
        return Verdict.SUPPORTED, (
            f"improvement {cmp.effect:.4g} >= {min_effect:g} and p = {cmp.p_value:.2g} < {alpha:g}"
        )
    if cmp.ci_high < min_effect:
        level = f"{cmp.ci_level:.0%} CI"
        if cmp.ci_high < -min_effect:
            why = f"{level} [{cmp.ci_low:.4g}, {cmp.ci_high:.4g}]: confidently worse"
        elif cmp.ci_low > -min_effect:
            why = f"{level} [{cmp.ci_low:.4g}, {cmp.ci_high:.4g}] is inside ±{min_effect:g}: no meaningful effect"
        else:
            why = f"{level} upper bound {cmp.ci_high:.4g} < {min_effect:g}: effect too small to matter"
        return Verdict.REFUTED, why
    return Verdict.INCONCLUSIVE, (
        f"improvement {cmp.effect:.4g}, p = {cmp.p_value:.2g}, "
        f"{cmp.ci_level:.0%} CI [{cmp.ci_low:.4g}, {cmp.ci_high:.4g}]"
    )


@dataclass(frozen=True)
class GuardrailCheck:
    metric: str
    regression: float  # fraction of the baseline by which it got worse (negative = better)
    max_regression: float
    ok: bool
    note: str = ""


def check_guardrail(
    g: Guardrail, treatment: Sequence[float] | None, baseline: Sequence[float] | None
) -> GuardrailCheck:
    if not treatment or not baseline:
        # Fail closed: a guardrail we cannot measure is not satisfied.
        return GuardrailCheck(g.metric, math.nan, g.max_regression, False, "metric not reported")
    mean_t, mean_b = float(np.mean(treatment)), float(np.mean(baseline))
    worse = (mean_t - mean_b) if g.direction == "min" else (mean_b - mean_t)
    if mean_b == 0.0:
        regression = 0.0 if worse <= 0 else math.inf
    else:
        regression = worse / abs(mean_b)
    return GuardrailCheck(g.metric, regression, g.max_regression, regression <= g.max_regression)


@dataclass(frozen=True)
class VerdictResult:
    verdict: Verdict
    reason: str
    min_effect: float
    alpha: float
    primary: Comparison
    guardrails: tuple[GuardrailCheck, ...] = ()

    def to_dict(self) -> dict:
        d = asdict(self)
        d["verdict"] = str(self.verdict)
        return d


def evaluate(
    contract: Contract,
    metric: str,
    min_effect: float,
    treatment: Mapping[str, Sequence[float]],
    baseline: Mapping[str, Sequence[float]],
) -> VerdictResult:
    """Compute the verdict for one pre-registered comparison.

    ``treatment`` and ``baseline`` map metric names to per-seed values on the
    validation split.
    """
    m = contract.metric(metric)
    if min_effect < m.min_effect:
        raise ValueError(f"min_effect {min_effect} is looser than the contract floor {m.min_effect}")
    if metric not in treatment:
        raise KeyError(f"treatment did not report {metric!r}")
    if metric not in baseline:
        raise KeyError(f"baseline did not report {metric!r}")

    cmp = welch(treatment[metric], baseline[metric], metric=metric, direction=m.direction, ci_level=contract.ci_level)
    verdict, reason = decide(cmp, min_effect, contract.alpha)
    checks = tuple(check_guardrail(g, treatment.get(g.metric), baseline.get(g.metric)) for g in contract.guardrails)
    failed = [c for c in checks if not c.ok]
    if verdict == Verdict.SUPPORTED and failed:
        names = ", ".join(
            f"{c.metric} {c.note}" if c.note else f"{c.metric} worse by {c.regression:.1%} (limit {c.max_regression:.0%})"
            for c in failed
        )
        verdict, reason = Verdict.REFUTED, f"guardrail failed: {names}"
    return VerdictResult(verdict, reason, min_effect, contract.alpha, cmp, checks)
