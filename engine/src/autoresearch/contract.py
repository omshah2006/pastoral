"""The evaluation contract: set once per project, before any agent runs.

It has two parts:

* A target (optional): what "better" means (metrics, directions, minimum
  effects) and what may not get worse (guardrails). Optimization projects have
  one; open-ended projects, which look for findings rather than a better
  number, leave it empty.
* A standard of evidence (always): which kinds of check count, the
  statistical rules, and the held-back split confirmations run on. It is
  locked when the project starts. Every finding needs a check the platform
  runs; nothing an agent merely asserts counts.

Agents can make a pre-registration stricter than the contract but never looser.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Metric:
    name: str
    direction: str  # "min" (lower is better) or "max"
    min_effect: float  # smallest improvement worth calling real, in metric units
    description: str = ""

    def __post_init__(self) -> None:
        if self.direction not in ("min", "max"):
            raise ValueError(f"metric {self.name}: direction must be 'min' or 'max'")
        if self.min_effect < 0:
            raise ValueError(f"metric {self.name}: min_effect must be >= 0")


@dataclass(frozen=True)
class Guardrail:
    metric: str
    direction: str  # direction in which the metric is better
    max_regression: float  # allowed worsening as a fraction of the baseline, e.g. 0.10

    def __post_init__(self) -> None:
        if self.direction not in ("min", "max"):
            raise ValueError(f"guardrail {self.metric}: direction must be 'min' or 'max'")


CHECK_KINDS = ("improvement", "comparison", "computation", "proof")
CHECK_TEXT = {
    "improvement": "the change beats main on a target metric",
    "comparison": "a measure differs between a treatment and a control condition (for example, a shuffled or "
                  "random baseline) by at least a pre-registered amount",
    "computation": "a check the code reports as pass (1) or fail (0) holds on every run",
    "proof": "Lean (with Mathlib) accepts a proof of the pre-registered theorem statement: no sorry, only the "
             "standard axioms",
}


@dataclass(frozen=True)
class Contract:
    metrics: tuple[Metric, ...] = ()  # the target; empty for an open-ended project
    guardrails: tuple[Guardrail, ...] = ()
    alpha: float = 0.05
    ci_level: float = 0.90
    discovery_seeds: int = 5  # runs per arm when a statistical pre-registration doesn't say; versions are scored on these
    seed_step: int = 5  # no longer used (seeds were once added in rounds); kept so stored contracts load
    max_seeds: int = 50  # the most runs per arm an agent may set for a statistical test
    replication_seeds: int = 5  # no longer used (a confirmation uses the agent's own n); kept so stored contracts load
    stale_after: int = 3
    splits: tuple[str, ...] = field(default=("val", "test"))
    checks: tuple[str, ...] = ()  # kinds of check that count; empty means every kind this project can use
    # Open-ended projects replicate on this split: data or models held back from discovery runs.
    holdout: str = "test"

    def __post_init__(self) -> None:
        unknown = [c for c in self.checks if c not in CHECK_KINDS]
        if unknown:
            raise ValueError(f"unknown check kinds: {', '.join(unknown)}; choose from {', '.join(CHECK_KINDS)}")
        if "improvement" in self.checks and not self.metrics:
            raise ValueError("an improvement check needs a target metric")
        if not 0 < self.alpha < 1 or not 0 < self.ci_level < 1:
            raise ValueError("alpha and ci_level must be between 0 and 1")
        if self.discovery_seeds < 2 or self.replication_seeds < 2:
            raise ValueError("the t-test needs at least 2 seeds per arm")
        if self.max_seeds < self.discovery_seeds:
            raise ValueError("max_seeds must be >= discovery_seeds")

    @property
    def has_target(self) -> bool:
        return bool(self.metrics)

    @property
    def allowed_checks(self) -> tuple[str, ...]:
        if self.checks:  # a proof is an exact computation, so a contract that accepts computations accepts proofs
            return self.checks + (("proof",) if "computation" in self.checks and "proof" not in self.checks else ())
        return CHECK_KINDS if self.has_target else ("comparison", "computation", "proof")

    @property
    def primary(self) -> Metric:
        if not self.metrics:
            raise KeyError("this project has no target metric")
        return self.metrics[0]

    def metric(self, name: str) -> Metric:
        for m in self.metrics:
            if m.name == name:
                return m
        raise KeyError(f"metric {name!r} is not in the evaluation contract")

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Contract:
        raw = json.loads(text)
        raw["metrics"] = tuple(Metric(**m) for m in raw.get("metrics", ()))
        raw["guardrails"] = tuple(Guardrail(**g) for g in raw.get("guardrails", ()))
        raw["splits"] = tuple(raw.get("splits", ("val", "test")))
        raw["checks"] = tuple(raw.get("checks", ()))
        return cls(**raw)


# Metric presets offered at project setup. Minimum effects are starting points;
# the user sets the real floor once, in the contract.
ML_PRESETS: dict[str, Metric] = {
    "loss": Metric("loss", "min", 0.01, "Cross-entropy loss"),
    "perplexity": Metric("perplexity", "min", 0.5, "Perplexity"),
    "accuracy": Metric("accuracy", "max", 0.005, "Accuracy or benchmark score"),
    "steps_to_target": Metric("steps_to_target", "min", 100, "Steps (or FLOPs) to reach a target loss"),
    "throughput": Metric("throughput", "max", 0.0, "Examples or tokens per second"),
    "ece": Metric("ece", "min", 0.005, "Expected calibration error"),
}


# -- from the app's forms and the lead's brief (JSON), with errors a person can act on ------------------


def whole(value: Any, what: str, low: int, high: int) -> int:
    """A whole number from JSON in [low, high], or a ValueError the app can show (never a 500)."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{what} must be a whole number from {low} to {high}")
    try:
        number = float(value) if isinstance(value, float) else int(value)
    except ValueError:
        raise ValueError(f"{what} must be a whole number from {low} to {high}") from None
    if not (math.isfinite(number) and number == int(number) and low <= number <= high):
        raise ValueError(f"{what} must be a whole number from {low} to {high}")
    return int(number)


def _finite(value: Any, what: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{what} must be a finite number")
    return number


def contract_from(body: Any) -> Contract:
    """Build an evaluation contract from the setup form. The first metric is primary."""
    if not isinstance(body, dict):
        raise ValueError("contract must be a JSON object")
    metrics = body.get("metrics") or []
    guardrails = body.get("guardrails") or []
    checks = body.get("checks") or []
    if not (isinstance(checks, list) and all(isinstance(c, str) for c in checks)):
        raise ValueError("contract checks must be a list of check kinds")
    if not metrics and not body.get("open_ended"):
        raise ValueError("the contract needs a target metric, or open_ended: true for a project that looks for "
                         "findings instead of a better number")
    if not metrics and guardrails:
        raise ValueError("guardrails need a target metric")
    if not (isinstance(metrics, list) and all(isinstance(m, dict) for m in metrics)):
        raise ValueError("contract metrics must be a list of objects")
    if not (isinstance(guardrails, list) and all(isinstance(g, dict) for g in guardrails)):
        raise ValueError("contract guardrails must be a list of objects")
    try:
        return Contract(
            metrics=tuple(Metric(str(m["name"]), str(m["direction"]), _finite(m["min_effect"], f"{m['name']} min_effect"),
                                 str(m.get("description") or "")) for m in metrics),
            guardrails=tuple(Guardrail(str(g["metric"]), str(g["direction"]),
                                       _finite(g["max_regression"], f"{g['metric']} max_regression"))
                             for g in guardrails),
            checks=tuple(checks),
            **{k: _finite(body[k], k) for k in ("alpha", "ci_level") if body.get(k) is not None},
            **{k: whole(body[k], k, 2, 100) for k in ("discovery_seeds", "replication_seeds", "max_seeds")
               if body.get(k) is not None},
        )
    except KeyError as e:
        raise ValueError(f"contract is missing {e}") from None
