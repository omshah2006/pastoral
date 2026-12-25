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
import re
from dataclasses import asdict, dataclass, field, replace
from typing import Any

from .contract import CHECK_KINDS, Contract
from .models import HypothesisType

PROTECTED_DIR = ".autoresearch/"
PREREG_DIR = ".autoresearch/preregistrations"
MAX_CONDITIONS = 12  # a sweep tests at most this many settings
DETERMINISTIC, STATISTICAL = "deterministic", "statistical"
EVIDENCE = (DETERMINISTIC, STATISTICAL)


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
    # How the claim is checked. None is an improvement check (beat main on a target metric). Otherwise
    # {"kind": "comparison", "measure", "better", "config", "treatment", "control"} or
    # {"kind": "computation", "measure", "config", "condition"?, "must_fail"}. See ``_check``.
    check: dict | None = None
    # Findings this test would show to be wrong (for example, that their check passed for a trivial reason). If
    # it becomes a finding itself, the platform withdraws them.
    invalidates: list[str] = field(default_factory=list)
    # "deterministic": the code gives the same output every run, so one run is the evidence (seeds is 1).
    # "statistical": it varies, so seeds is the agent's n and the platform runs a sequential test up to it.
    # Empty in files locked before the choice existed; those are statistical.
    evidence: str = ""

    @property
    def kind(self) -> str:
        return (self.check or {}).get("kind", "improvement")

    @property
    def deterministic(self) -> bool:
        return self.evidence == DETERMINISTIC

    def runs_text(self) -> str:
        return "one run" if self.deterministic else f"up to {self.seeds} seeds"

    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode()).hexdigest()

    def canonical_json(self) -> str:  # empty fields added later are left out, so older files hash the same
        body = asdict(self)
        if body["check"] is None:
            del body["check"]
        if not body["invalidates"]:
            del body["invalidates"]
        if not body["evidence"]:
            del body["evidence"]
        return json.dumps(body, sort_keys=True, indent=2) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Preregistration:
        return cls(**json.loads(text))


def prereg_path(label: str, trial: int = 1) -> str:
    """Each trial of a hypothesis has its own pre-registration file: H3.json, then H3.t2.json, H3.t3.json, ..."""
    return f"{PREREG_DIR}/{label}.json" if trial == 1 else f"{PREREG_DIR}/{label}.t{trial}.json"


def build(fields: dict[str, Any], *, label: str, contract: Contract) -> Preregistration:
    """Validate an agent's pre-registration against the contract.

    The agent may tighten the contract (larger minimum effect) but never loosen
    it. It chooses the evidence the work needs: one run of deterministic code,
    or a statistical test with the number of runs it sets.
    """
    claim = str(fields.get("claim") or "").strip()
    if not claim:
        raise PreregistrationError("claim is required")

    try:
        htype = HypothesisType(fields.get("type", HypothesisType.IMPROVEMENT))
    except ValueError:
        raise PreregistrationError("type must be 'improvement' or 'explanation'") from None

    invalidates = _invalidates(fields.get("invalidates"))
    evidence = _evidence(fields.get("evidence"))
    check = _check(fields.get("check"), contract, evidence)
    if check is not None and check["kind"] == "proof":
        if fields.get("evidence") not in (None, "", DETERMINISTIC):
            raise PreregistrationError("a proof is checked once by Lean, so its evidence is \"deterministic\"")
        evidence = DETERMINISTIC
    if check is not None:
        return replace(_build_check(fields, claim=claim, check=check, label=label, contract=contract,
                                    evidence=evidence), invalidates=invalidates, evidence=evidence)
    if "improvement" not in contract.allowed_checks:
        raise PreregistrationError(
            "this project has no target metric, so every claim needs a check: a comparison (a measure under a "
            "treatment condition against a control) or a computation (a check the code reports as pass or fail)")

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

    est_cost = float(fields.get("est_cost") or 0.0)
    if est_cost < 0:
        raise PreregistrationError("est_cost must be >= 0")

    return Preregistration(
        hypothesis=label,
        claim=claim,
        type=str(htype),
        metric=metric.name,
        min_effect=min_effect,
        seeds=_seeds(fields, contract, evidence),
        evidence=evidence,
        est_cost=est_cost,
        prediction=str(fields.get("prediction") or "").strip(),
        invalidates=invalidates,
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


def _evidence(raw: Any) -> str:
    """The agent's tool requires a choice; callers that predate it (and tests) get statistical."""
    if raw in (None, ""):
        return STATISTICAL
    if raw not in EVIDENCE:
        raise PreregistrationError(
            "evidence must be \"deterministic\" (the code gives the same output on every run, so one run settles "
            "it) or \"statistical\" (the output varies between runs, so seeds sets how many runs you need)")
    return str(raw)


def _seeds(fields: dict[str, Any], contract: Contract, evidence: str) -> int:
    """How many runs per arm: one for deterministic code; the agent's n for a statistical test."""
    raw = fields.get("seeds")
    if evidence == DETERMINISTIC:
        if raw not in (None, 1):
            raise PreregistrationError("deterministic evidence is one run, so seeds must be 1 (or left out). If "
                                       "the output varies between runs, pre-register statistical evidence")
        return 1
    if raw is None:
        return contract.discovery_seeds
    try:
        seeds = int(raw)
    except (TypeError, ValueError):
        raise PreregistrationError("seeds must be a whole number") from None
    if not 2 <= seeds <= contract.max_seeds:
        raise PreregistrationError(f"seeds must be between 2 and {contract.max_seeds}")
    return seeds


def _build_check(fields: dict[str, Any], *, claim: str, check: dict, label: str, contract: Contract,
                 evidence: str) -> Preregistration:
    """A comparison or computation check: the agent names its own measure, so the target metric doesn't apply."""
    if fields.get("sweep"):
        raise PreregistrationError("a sweep searches settings for an improvement; it can't be combined with a "
                                   f"{check['kind']} check")
    measure = check.get("measure", "proved")
    if check["kind"] == "proof":
        if fields.get("expected"):
            raise PreregistrationError("a proof check has no numeric prediction: leave expected out (Lean either "
                                       "accepts the proof or it doesn't)")
        min_effect, names = 0.0, []
    elif check["kind"] == "comparison":
        raw = fields.get("min_effect")
        if raw is None:
            raise PreregistrationError("a comparison needs min_effect: the smallest difference (in the measure's units) "
                                       "that would matter. Without one, 'no effect' could never be refuted")
        min_effect = float(raw)
        if not (math.isfinite(min_effect) and min_effect > 0):
            raise PreregistrationError("min_effect must be a positive number")
        names = [measure]
    else:
        min_effect = 0.0
        names = ["pass_rate"]
    est_cost = float(fields.get("est_cost") or 0.0)
    if est_cost < 0:
        raise PreregistrationError("est_cost must be >= 0")
    # A check's finding is a claim about the world, not a better baseline, so it is an explanation. In a project
    # with no target its code still joins main (see Engine._merges_code), so later work can build on it.
    return Preregistration(
        hypothesis=label, claim=claim, type=str(HypothesisType.EXPLANATION), metric=measure, min_effect=min_effect,
        seeds=_seeds(fields, contract, evidence), est_cost=est_cost, prediction=str(fields.get("prediction") or "").strip(),
        expected=_expected_names(fields.get("expected"), names) if names else {}, sweep=None, check=check,
    )


def _expected_names(raw: Any, names: list[str]) -> dict[str, list[float]]:
    if not raw:
        return {}
    if not isinstance(raw, dict) or sorted(raw) != sorted(names):
        hint = ("the treatment-minus-control difference in the measure" if names != ["pass_rate"]
                else "the share of runs that pass, from 0 to 1")
        raise PreregistrationError(f"expected must be {{{', '.join(repr(n) for n in names)}: [low, high]}}: {hint}")
    out = {}
    for name in names:
        try:
            low, high = (float(x) for x in raw[name])
        except (TypeError, ValueError):
            raise PreregistrationError(f"expected[{name!r}] must be [low, high]") from None
        if not (math.isfinite(low) and math.isfinite(high)) or low > high:
            raise PreregistrationError(f"expected[{name!r}] must be two finite numbers with low <= high")
        out[name] = [low, high]
    return out


def _json_file(raw: Any, what: str) -> str:
    file = str(raw or "").strip()
    if not file or file.startswith(("/", PROTECTED_DIR)) or ".." in file.split("/") or not file.endswith(".json"):
        raise PreregistrationError(f"{what} must be a JSON file in the repository, outside .autoresearch/")
    return file


def _overrides(raw: Any, what: str) -> dict:
    if not isinstance(raw, dict) or not all(isinstance(k, str) and k for k in raw):
        raise PreregistrationError(f"{what} must map config keys to values, e.g. {{\"shuffle_pairs\": true}}")
    return raw


def _check(raw: Any, contract: Contract, evidence: str = STATISTICAL) -> dict | None:
    """Validate a check against the standard of evidence. None means an improvement check."""
    if raw is None or raw == {} or (isinstance(raw, dict) and raw.get("kind") == "improvement" and len(raw) == 1):
        return None
    if not isinstance(raw, dict):
        raise PreregistrationError("check must be an object with a kind")
    kind = raw.get("kind")
    if kind not in CHECK_KINDS:
        raise PreregistrationError(f"check.kind must be one of: {', '.join(CHECK_KINDS)}")
    if kind not in contract.allowed_checks:
        raise PreregistrationError(f"this project's standard of evidence doesn't accept {kind} checks; it accepts: "
                                   f"{', '.join(contract.allowed_checks)}")
    if kind == "proof":
        return _proof(raw)
    measure = str(raw.get("measure") or "").strip()
    if kind == "comparison":
        if not measure:
            raise PreregistrationError("a comparison needs measure: the name the code reports the value under")
        better = raw.get("better")
        if better not in ("higher", "lower"):
            raise PreregistrationError("check.better must be 'higher' or 'lower': the direction you predict for "
                                       "treatment relative to control")
        treatment, control = _overrides(raw.get("treatment"), "check.treatment"), _overrides(raw.get("control"),
                                                                                              "check.control")
        if treatment == control:
            raise PreregistrationError("the treatment and control conditions must differ")
        extra = sorted(set(raw) - {"kind", "measure", "better", "config", "treatment", "control"})
        if extra:
            raise PreregistrationError(f"check has unknown fields: {', '.join(extra)}")
        return {"kind": kind, "measure": measure, "better": better, "config": _json_file(raw.get("config"), "check.config"),
                "treatment": treatment, "control": control}
    # computation. Run on varying inputs, it must also be shown able to fail, or a pass over random cases says
    # nothing. Deterministic code is one run of the criterion; a must-fail run is optional there.
    out = {"kind": kind, "measure": measure or "pass", "config": _json_file(raw.get("config"), "check.config")}
    if raw.get("condition") is not None:
        out["condition"] = _overrides(raw.get("condition"), "check.condition")
    if raw.get("must_fail") is None and evidence != DETERMINISTIC:
        raise PreregistrationError(
            "a statistical computation needs must_fail: config settings under which the check has to fail on every "
            "run (a known-false input, a deliberately broken bound, a planted counterexample). It shows the check "
            "can fail, so a pass can't come from a bug or a trivial case")
    if raw.get("must_fail") is not None:
        out["must_fail"] = _overrides(raw.get("must_fail"), "check.must_fail")
        if out["must_fail"] == out.get("condition", {}):
            raise PreregistrationError("must_fail must differ from the condition being checked")
    extra = sorted(set(raw) - {"kind", "measure", "config", "condition", "must_fail"})
    if extra:
        raise PreregistrationError(f"check has unknown fields: {', '.join(extra)}")
    return out


LEAN_NAME = re.compile(r"^[A-Za-z_\u00C0-\u024F\u0370-\u03FF][\w.'\u00C0-\u024F\u0370-\u03FF\u2080-\u209C!?]*$")


def _proof(raw: dict) -> dict:
    """A Lean proof: the file, the theorem's name, and its statement, locked before the proof is written."""
    file = str(raw.get("file") or "").strip()
    if not file or file.startswith(("/", PROTECTED_DIR)) or ".." in file.split("/") or not file.endswith(".lean"):
        raise PreregistrationError("check.file must be a .lean file in the repository, outside .autoresearch/, "
                                   "e.g. proofs/H12.lean")
    theorem = str(raw.get("theorem") or "").strip()
    if not LEAN_NAME.match(theorem):
        raise PreregistrationError("check.theorem must be the Lean name of the theorem that proves the claim, "
                                   "e.g. H12.main")
    statement = " ".join(str(raw.get("statement") or "").split())
    if not statement or ":=" in statement:
        raise PreregistrationError("check.statement must be the theorem's statement as a Lean proposition (what "
                                   "follows the colon in `theorem name : ...`), with no proof")
    opens = raw.get("opens") or []
    if not isinstance(opens, list) or not all(isinstance(o, str) and LEAN_NAME.match(o) for o in opens):
        raise PreregistrationError("check.opens must list namespaces to open when reading the statement, "
                                   "e.g. [\"Real\", \"Finset\"]")
    extra = sorted(set(raw) - {"kind", "file", "theorem", "statement", "opens"})
    if extra:
        raise PreregistrationError(f"check has unknown fields: {', '.join(extra)}")
    return {"kind": "proof", "file": file, "theorem": theorem, "statement": statement} | (
        {"opens": opens} if opens else {})


FINDING_LABEL = re.compile(r"^F[1-9][0-9]*$")


def _invalidates(raw: Any) -> list[str]:
    if raw in (None, [], ""):
        return []
    if not isinstance(raw, list) or not all(isinstance(x, str) and FINDING_LABEL.match(x.strip()) for x in raw):
        raise PreregistrationError("invalidates must list finding labels, e.g. [\"F6\"]")
    return sorted({x.strip() for x in raw}, key=lambda x: int(x[1:]))
