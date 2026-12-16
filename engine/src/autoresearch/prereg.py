"""Pre-registration: what a hypothesis claims and how it will be judged, locked
before any code changes.

The pre-registration is written to ``.autoresearch/preregistrations/<label>.json``
and committed as the first commit on the hypothesis branch. Its SHA-256 is
stored in the database, and the engine refuses to run a branch whose later
commits touch ``.autoresearch/``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any

from .contract import Contract
from .models import HypothesisType

PROTECTED_DIR = ".autoresearch/"
PREREG_DIR = ".autoresearch/preregistrations"


class PreregistrationError(ValueError):
    pass


@dataclass(frozen=True)
class Preregistration:
    hypothesis: str  # node label, e.g. "H3"
    claim: str
    type: str  # HypothesisType value
    metric: str
    min_effect: float
    seeds: int
    est_cost: float  # estimated compute in GPU-hours (CPU-hours when local)
    prediction: str = ""  # what the agent expects to observe, in words

    def canonical_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, indent=2) + "\n"

    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode()).hexdigest()

    @classmethod
    def from_json(cls, text: str) -> Preregistration:
        return cls(**json.loads(text))


def prereg_path(label: str) -> str:
    return f"{PREREG_DIR}/{label}.json"


def build(fields: dict[str, Any], *, label: str, contract: Contract) -> Preregistration:
    """Validate an agent's pre-registration against the contract.

    The agent may tighten the contract (larger minimum effect, more seeds) but
    never loosen it. Omitted fields take the contract's values.
    """
    claim = str(fields.get("claim") or "").strip()
    if not claim:
        raise PreregistrationError("claim is required")

    try:
        htype = HypothesisType(fields.get("type", HypothesisType.IMPROVEMENT))
    except ValueError:
        raise PreregistrationError("type must be 'improvement' or 'explanation'") from None

    metric_name = fields.get("metric") or contract.primary.name
    try:
        metric = contract.metric(metric_name)
    except KeyError as e:
        options = ", ".join(m.name for m in contract.metrics)
        raise PreregistrationError(f"{e.args[0]}; choose one of: {options}") from None

    min_effect = fields.get("min_effect")
    min_effect = metric.min_effect if min_effect is None else float(min_effect)
    if min_effect < metric.min_effect:
        raise PreregistrationError(
            f"min_effect {min_effect:g} is looser than the project floor {metric.min_effect:g} for {metric.name}"
        )

    seeds = fields.get("seeds")
    seeds = contract.discovery_seeds if seeds is None else int(seeds)
    if not contract.discovery_seeds <= seeds <= contract.max_seeds:
        raise PreregistrationError(f"seeds must be between {contract.discovery_seeds} and {contract.max_seeds}")

    est_cost = float(fields.get("est_cost") or 0.0)
    if est_cost < 0:
        raise PreregistrationError("est_cost must be >= 0")

    return Preregistration(
        hypothesis=label,
        claim=claim,
        type=str(htype),
        metric=metric.name,
        min_effect=min_effect,
        seeds=seeds,
        est_cost=est_cost,
        prediction=str(fields.get("prediction") or "").strip(),
    )
