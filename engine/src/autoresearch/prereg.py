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
import math
from dataclasses import asdict, dataclass, field
from typing import Any

from .contract import Contract
from .models import HypothesisType

PROTECTED_DIR = ".autoresearch/"
PREREG_DIR = ".autoresearch/preregistrations"
MAX_CONDITIONS = 12  # a sweep tests at most this many settings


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
    # Expected change in each contract metric (treatment minus baseline, in metric units) as [low, high].
    # A result outside these ranges is a surprise, and only surprises get an agent's analysis.
    expected: dict[str, list[float]] = field(default_factory=dict)
    # A sweep: {"file": a JSON config, "conditions": [{key: value, ...}, ...]}. The platform runs every
    # condition, takes the best on validation, and that one alone is judged and replicated.
    sweep: dict | None = None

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
        expected=_expected(fields.get("expected"), contract),
        sweep=_sweep(fields.get("sweep")),
    )


def _expected(raw: Any, contract: Contract) -> dict[str, list[float]]:
    """Numeric predictions: a [low, high] range for every contract metric, or none at all."""
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise PreregistrationError("expected must map each metric name to [low, high]")
    names = [m.name for m in contract.metrics]
    unknown = sorted(set(raw) - set(names))
    if unknown:
        raise PreregistrationError(f"expected names metrics not in the contract: {', '.join(unknown)}")
    missing = [n for n in names if n not in raw]
    if missing:
        raise PreregistrationError(f"expected needs a range for every contract metric; missing: {', '.join(missing)}")
    out = {}
    for name in names:
        rng = raw[name]
        try:
            low, high = (float(x) for x in rng)
        except (TypeError, ValueError):
            raise PreregistrationError(f"expected[{name!r}] must be [low, high]") from None
        if not (math.isfinite(low) and math.isfinite(high)) or low > high:
            raise PreregistrationError(f"expected[{name!r}] must be two finite numbers with low <= high")
        out[name] = [low, high]
    return out


def _sweep(raw: Any) -> dict | None:
    if not raw:
        return None
    if not isinstance(raw, dict):
        raise PreregistrationError("sweep must be {\"file\": ..., \"conditions\": [...]}")
    file = str(raw.get("file") or "").strip()
    if not file or file.startswith(("/", PROTECTED_DIR)) or ".." in file.split("/") or not file.endswith(".json"):
        raise PreregistrationError("sweep.file must be a JSON file in the repository, outside .autoresearch/")
    conditions = raw.get("conditions")
    if not isinstance(conditions, list) or not 2 <= len(conditions) <= MAX_CONDITIONS:
        raise PreregistrationError(f"sweep.conditions must list between 2 and {MAX_CONDITIONS} settings")
    seen = set()
    for c in conditions:
        if not isinstance(c, dict) or not c or not all(isinstance(k, str) and k for k in c):
            raise PreregistrationError("each sweep condition must map config keys to values, "
                                       "e.g. {\"optimizer.lr\": 0.01}")
        key = json.dumps(c, sort_keys=True)
        if key in seen:
            raise PreregistrationError(f"sweep condition {key} is listed twice")
        seen.add(key)
    extra = sorted(set(raw) - {"file", "conditions"})
    if extra:
        raise PreregistrationError(f"sweep has unknown fields: {', '.join(extra)}")
    return {"file": file, "conditions": conditions}
