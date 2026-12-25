"""Verdicts are computed here, by code, never by an agent.

For a pre-registered metric with minimum effect d (in the metric's units):

* Supported:    the improvement is >= d and Welch's t-test gives p < alpha.
* Refuted:      the upper end of the confidence interval for the improvement
                is below d. We are confident the effect is too small to matter
                (including the case where the change made things worse).
* Inconclusive: neither. The test ends there; the agent may run a larger one.

How much evidence a claim needs depends on the work, and the agent says which
when it pre-registers:

* Deterministic: the code gives the same output on every run (an exact
  computation, a construction, a proof checker). One run is the evidence: the
  pre-registered criterion is checked on its output, with nothing to average.
* Statistical: the output varies from run to run. The agent sets the number of
  runs n, and the platform looks at the data a few times on the way to n (a
  group-sequential test). Looks spend alpha by an O'Brien-Fleming type
  spending function, and their boundaries are set so the chance of a false
  positive across all looks is alpha: stopping early never inflates it. Early
  looks need very strong evidence; the last needs about what a single test
  would. Refuting early also needs a stricter interval than at the end.

"Improvement" is signed so that positive is always better: baseline minus
treatment for lower-is-better metrics, treatment minus baseline otherwise.
A supported result that breaks a guardrail is refuted.

Open-ended checks use the same rule:

* Comparison: a measure under a treatment condition against a control
  condition, run on the same seeds. The effect is signed so that positive is
  the pre-registered direction, and the test is paired (each seed is one
  pair), which is the right test when both conditions share their seeds.
* Computation: the code reports a check as 1 (pass) or 0 (fail) on each run.
  Supported only if every run passes; refuted if any run fails. The check
  also runs under must-fail settings (a known-false input), where every run
  has to fail; one that passes there can't fail at all, so it is refuted.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

import numpy as np
from scipy import optimize, stats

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


def exact(treatment: Sequence[float], baseline: Sequence[float] | None, *, metric: str,
          direction: str) -> Comparison:
    """One run per arm of deterministic code: the difference is known exactly. Without a baseline (a single
    computed value), the effect is the value itself."""
    t = float(_one(treatment, metric))
    b = float(_one(baseline, metric)) if baseline is not None else 0.0
    effect = (b - t) if direction == "min" else (t - b)
    return Comparison(metric=metric, direction=direction, n_treatment=1, n_baseline=0 if baseline is None else 1,
                      mean_treatment=t, mean_baseline=b, effect=effect, se=0.0, df=math.inf,
                      p_value=0.0 if effect != 0.0 else 1.0, ci_level=1.0, ci_low=effect, ci_high=effect)


def _one(values: Sequence[float], metric: str) -> float:
    v = np.asarray(values, dtype=float)
    if v.size < 1:
        raise ValueError(f"{metric!r} has no value")
    if not np.all(np.isfinite(v)):
        raise ValueError(f"{metric!r} must be finite")
    if v.size > 1 and not np.all(v == v[0]):
        raise ValueError(f"{metric!r} differs between runs ({v.min():.6g} to {v.max():.6g}), so the code isn't "
                         "deterministic; pre-register statistical evidence instead")
    return float(v[0])


def decide_exact(cmp: Comparison, min_effect: float) -> tuple[Verdict, str]:
    """A deterministic result meets the criterion or it doesn't: there is no noise to be inconclusive about."""
    if cmp.effect >= min_effect and cmp.effect > 0:
        return Verdict.SUPPORTED, f"improvement {cmp.effect:.6g} >= {min_effect:g} (one deterministic run)"
    return Verdict.REFUTED, f"improvement {cmp.effect:.6g} doesn't reach {min_effect:g} (one deterministic run)"


# ---------------------------------------------------------------- sequential looks

MAX_LOOKS = 4


@dataclass(frozen=True)
class Look:
    """One look at the data in a sequential test: how many runs it has, and what it needs to stop."""
    index: int  # 1-based
    count: int  # how many looks the test has
    n: int  # runs per arm at this look
    alpha: float  # this look's nominal level: supported if p < alpha
    ci_level: float  # refuted if the upper end of this interval is below the minimum effect

    @property
    def final(self) -> bool:
        return self.index == self.count

    def text(self) -> str:
        return "" if self.count == 1 else f" (look {self.index} of {self.count}, {self.n} runs)"


def spend(t: float, alpha: float) -> float:
    """Lan-DeMets O'Brien-Fleming type spending: the share of alpha used by information fraction t."""
    if t >= 1.0:
        return alpha
    z = float(stats.norm.ppf(1.0 - alpha / 2.0))
    return float(2.0 - 2.0 * stats.norm.cdf(z / math.sqrt(t)))


def looks(n: int, alpha: float, ci_level: float) -> list[Look]:
    """The looks a statistical test of n runs takes: up to MAX_LOOKS, evenly spaced, each with at least 3 runs.

    Each look's threshold is a group-sequential boundary: the z boundaries c_1..c_K are set so that, with no real
    effect, the chance of first crossing at look k is exactly the alpha spent between looks k-1 and k (the z
    statistics at looks i <= j correlate as sqrt(n_i / n_j)). So the chance of a false positive at any look is
    alpha. A look is supported when its t-test p-value is below the boundary's nominal level. Refuting early uses
    a stricter interval (the spending applied to the interval's miss rate); the last look refutes at the
    contract's interval.
    """
    if n < 2:
        raise ValueError("a statistical test needs at least 2 runs per arm")
    k = max(1, min(MAX_LOOKS, n // 3))  # a look every 3 runs at most: earlier ones could almost never stop
    sizes = sorted({max(2, math.ceil(n * i / k)) for i in range(1, k + 1)})
    fractions = [size / n for size in sizes]
    nominal = [alpha] if len(sizes) == 1 else [2.0 * float(stats.norm.sf(c)) for c in _boundaries(fractions, alpha)]
    miss = 1.0 - ci_level
    out, missed = [], 0.0
    for i, (size, t, level) in enumerate(zip(sizes, fractions, nominal), 1):
        m = spend(t, miss)
        final = i == len(sizes)
        out.append(Look(i, len(sizes), size, level, ci_level if final else 1.0 - (m - missed)))
        missed = m
    return out


def _boundaries(fractions: list[float], alpha: float) -> list[float]:
    """Two-sided z boundaries for looks at these information fractions under O'Brien-Fleming type spending."""
    cs: list[float] = []
    for k, t in enumerate(fractions):
        stay = 1.0 - spend(t, alpha)  # chance of crossing at none of looks 1..k
        if k == 0:
            cs.append(float(stats.norm.ppf(1.0 - (1.0 - stay) / 2.0)))
            continue
        ts = fractions[: k + 1]
        cov = np.array([[math.sqrt(min(a, b) / max(a, b)) for b in ts] for a in ts])
        mvn = stats.multivariate_normal(mean=np.zeros(k + 1), cov=cov, seed=0)  # seeded: the same n, the same plan

        def gap(c: float) -> float:
            upper = np.array(cs + [c])
            return float(mvn.cdf(upper, lower_limit=-upper)) - stay

        cs.append(float(optimize.brentq(gap, 0.5, 12.0, xtol=1e-6)))
    return cs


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


def paired(
    treatment: Sequence[float],
    control: Sequence[float],
    *,
    metric: str,
    direction: str,
    ci_level: float = 0.90,
) -> Comparison:
    """Paired t-test on per-seed differences. ``direction`` "max": the claim is that treatment is higher."""
    t = np.asarray(treatment, dtype=float)
    c = np.asarray(control, dtype=float)
    if t.size != c.size:
        raise ValueError("a paired comparison needs the same seeds in both conditions")
    if t.size < 2:
        raise ValueError("the paired t-test needs at least 2 seeds")
    if not (np.all(np.isfinite(t)) and np.all(np.isfinite(c))):
        raise ValueError("measure values must be finite")
    diff = (c - t) if direction == "min" else (t - c)
    effect = float(diff.mean())
    common = dict(metric=metric, direction=direction, n_treatment=int(t.size), n_baseline=int(c.size),
                  mean_treatment=float(t.mean()), mean_baseline=float(c.mean()), effect=effect, ci_level=ci_level)
    sd = float(diff.std(ddof=1))
    if sd == 0.0:
        return Comparison(se=0.0, df=math.inf, p_value=1.0 if effect == 0.0 else 0.0, ci_low=effect, ci_high=effect,
                          **common)
    se = sd / math.sqrt(diff.size)
    df = float(diff.size - 1)
    p_value = float(2.0 * stats.t.sf(abs(effect / se), df))
    q = float(stats.t.ppf(0.5 + ci_level / 2.0, df))
    return Comparison(se=se, df=df, p_value=p_value, ci_low=effect - q * se, ci_high=effect + q * se, **common)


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
    *,
    look: Look | None = None,
    deterministic: bool = False,
) -> VerdictResult:
    """Compute the verdict for one pre-registered comparison.

    ``treatment`` and ``baseline`` map metric names to per-seed values on the
    validation split. ``look`` is the sequential look this is (None: one look at the contract's levels);
    ``deterministic`` judges one run of each by the criterion alone.
    """
    m = contract.metric(metric)
    if min_effect < m.min_effect:
        raise ValueError(f"min_effect {min_effect} is looser than the contract floor {m.min_effect}")
    if metric not in treatment:
        raise KeyError(f"treatment did not report {metric!r}")
    if metric not in baseline:
        raise KeyError(f"baseline did not report {metric!r}")

    alpha, ci_level = (look.alpha, look.ci_level) if look else (contract.alpha, contract.ci_level)
    if deterministic:
        cmp = exact(treatment[metric], baseline[metric], metric=metric, direction=m.direction)
        (verdict, reason), alpha = decide_exact(cmp, min_effect), 0.0
    else:
        cmp = welch(treatment[metric], baseline[metric], metric=metric, direction=m.direction, ci_level=ci_level)
        verdict, reason = decide(cmp, min_effect, alpha)
    checks = tuple(check_guardrail(g, treatment.get(g.metric), baseline.get(g.metric)) for g in contract.guardrails)
    failed = [c for c in checks if not c.ok]
    if verdict == Verdict.SUPPORTED and failed:
        names = ", ".join(
            f"{c.metric} {c.note}" if c.note else f"{c.metric} worse by {c.regression:.1%} (limit {c.max_regression:.0%})"
            for c in failed
        )
        verdict, reason = Verdict.REFUTED, f"guardrail failed: {names}"
    return VerdictResult(verdict, reason, min_effect, alpha, cmp, checks)


def evaluate_comparison(
    contract: Contract,
    measure: str,
    better: str,
    min_effect: float,
    treatment: Mapping[str, Sequence[float]],
    control: Mapping[str, Sequence[float]],
    *,
    look: Look | None = None,
    deterministic: bool = False,
) -> VerdictResult:
    """Verdict for a comparison check: treatment vs control on the agent's own measure.

    ``better`` is "higher" or "lower": the direction the claim predicts for treatment relative to control.
    """
    if measure not in treatment:
        raise KeyError(f"the treatment condition did not report {measure!r}")
    if measure not in control:
        raise KeyError(f"the control condition did not report {measure!r}")
    direction = "min" if better == "lower" else "max"
    alpha, ci_level = (look.alpha, look.ci_level) if look else (contract.alpha, contract.ci_level)
    if deterministic:
        cmp = exact(treatment[measure], control[measure], metric=measure, direction=direction)
        (verdict, reason), alpha = decide_exact(cmp, min_effect), 0.0
    else:
        cmp = paired(treatment[measure], control[measure], metric=measure, direction=direction, ci_level=ci_level)
        verdict, reason = decide(cmp, min_effect, alpha)
    reason = reason.replace("improvement", "difference", 1)
    return VerdictResult(verdict, reason, min_effect, alpha, cmp, ())


def evaluate_computation(contract: Contract, measure: str, values: Mapping[str, Sequence[float]], *,
                         must_fail: Mapping[str, Sequence[float]] | None = None, look: Look | None = None,
                         deterministic: bool = False) -> VerdictResult:
    """Verdict for a computation check: every run must report the check as passed (1).

    With ``must_fail`` (the same check under settings where it has to fail), every one of those runs must also
    report 0. A check that passes where it must fail can't tell the claim from its negation, so it is refuted.
    Deterministic code runs once. Run in sequential looks, a failure refutes at any look, and a pass counts only
    at the last one.
    """
    if measure not in values:
        raise KeyError(f"the check {measure!r} was not reported")
    v = np.asarray(values[measure], dtype=float)
    if v.size < (1 if deterministic else 2):
        raise ValueError("a computation check of code that varies between runs needs at least 2 runs")
    if not np.all(np.isin(v, (0.0, 1.0))):
        raise ValueError(f"the check {measure!r} must be reported as 0 (fail) or 1 (pass)")
    if must_fail is not None:
        if measure not in must_fail:
            raise KeyError(f"the must-fail condition did not report {measure!r}")
        m = np.asarray(must_fail[measure], dtype=float)
        if not np.all(np.isin(m, (0.0, 1.0))):
            raise ValueError(f"the check {measure!r} must be reported as 0 (fail) or 1 (pass)")
        passed_wrongly = int((m == 1.0).sum())
        if passed_wrongly:
            rate = float(v.mean())
            cmp = Comparison(metric=measure, direction="max", n_treatment=int(v.size), n_baseline=int(m.size),
                             mean_treatment=rate, mean_baseline=float(m.mean()), effect=rate, se=0.0, df=math.inf,
                             p_value=1.0, ci_level=contract.ci_level, ci_low=rate, ci_high=rate)
            return VerdictResult(Verdict.REFUTED, f"the check passed on {passed_wrongly} of {m.size} runs where it "
                                 "must fail, so it can't tell the claim from its negation", 0.0, contract.alpha, cmp, ())
    failed = int((v == 0.0).sum())
    rate = float(v.mean())
    cmp = Comparison(metric=measure, direction="max", n_treatment=int(v.size), n_baseline=0, mean_treatment=rate,
                     mean_baseline=0.0, effect=rate, se=0.0, df=math.inf, p_value=0.0 if failed == 0 else 1.0,
                     ci_level=contract.ci_level, ci_low=rate, ci_high=rate)
    if failed:
        return VerdictResult(Verdict.REFUTED, f"{failed} of {v.size} runs failed the check", 0.0, contract.alpha, cmp, ())
    if look is not None and not look.final:
        return VerdictResult(Verdict.INCONCLUSIVE, f"all {v.size} runs so far passed the check", 0.0, contract.alpha,
                             cmp, ())
    if deterministic:
        return VerdictResult(Verdict.SUPPORTED, "the check passed (one deterministic run)", 0.0, contract.alpha, cmp, ())
    return VerdictResult(Verdict.SUPPORTED, f"all {v.size} runs passed the check", 0.0, contract.alpha, cmp, ())
