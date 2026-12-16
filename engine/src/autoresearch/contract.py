"""The evaluation contract: set once per project, before any agent runs.

It fixes what "better" means (metrics, directions, minimum effects), what may
not get worse (guardrails), and the statistical rules. Agents can make a
pre-registration stricter than the contract but never looser.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field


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


@dataclass(frozen=True)
class Contract:
    metrics: tuple[Metric, ...]
    guardrails: tuple[Guardrail, ...] = ()
    alpha: float = 0.05
    ci_level: float = 0.90
    discovery_seeds: int = 5
    seed_step: int = 5
    max_seeds: int = 20
    replication_seeds: int = 5
    stale_after: int = 3
    splits: tuple[str, ...] = field(default=("val", "test"))

    def __post_init__(self) -> None:
        if not self.metrics:
            raise ValueError("a contract needs at least one metric")
        if self.discovery_seeds < 2 or self.replication_seeds < 2:
            raise ValueError("the t-test needs at least 2 seeds per arm")
        if self.max_seeds < self.discovery_seeds:
            raise ValueError("max_seeds must be >= discovery_seeds")

    @property
    def primary(self) -> Metric:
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
        raw["metrics"] = tuple(Metric(**m) for m in raw["metrics"])
        raw["guardrails"] = tuple(Guardrail(**g) for g in raw["guardrails"])
        raw["splits"] = tuple(raw.get("splits", ("val", "test")))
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
