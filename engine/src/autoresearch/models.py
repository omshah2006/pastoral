"""Enums and records shared across the engine.

Fields typed as plain ``str`` hold enum values; ``StrEnum`` members compare
equal to their strings, so ``node.status == Status.QUEUED`` works on rows
loaded straight from SQLite.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class NodeKind(StrEnum):
    QUESTION = "question"
    HYPOTHESIS = "hypothesis"


class Phase(StrEnum):
    SURVEY = "survey"
    HYPOTHESIZE = "hypothesize"
    DESIGN = "design"
    RUN = "run"
    ANALYZE = "analyze"
    CONCLUDE = "conclude"
    DONE = "done"


class Status(StrEnum):
    QUEUED = "queued"  # waiting for a free agent
    ACTIVE = "active"  # an agent or its jobs are working on it
    AWAITING_MERGE = "awaiting_merge"  # supported in discovery, waiting to replicate
    MERGED = "merged"  # replicated: an established finding
    CLOSED = "closed"  # refuted, failed replication, or broke the run
    PARKED = "parked"  # inconclusive at the seed cap, or stopped by an error
    REVERTED = "reverted"  # was merged, then failed a Doubt retest
    DUPLICATE = "duplicate"  # same claim as an earlier node
    DONE = "done"  # question nodes, once they have produced hypotheses


class Verdict(StrEnum):
    SUPPORTED = "supported"
    REFUTED = "refuted"
    INCONCLUSIVE = "inconclusive"


class HypothesisType(StrEnum):
    IMPROVEMENT = "improvement"  # merging it changes the baseline code
    EXPLANATION = "explanation"  # recorded in the ledger only


class FindingStatus(StrEnum):
    ESTABLISHED = "established"
    REVERTED = "reverted"


@dataclass
class Node:
    id: int
    project_id: int
    kind: str
    label: str
    parent_id: int | None
    origin: str  # root | hypothesize | surprise | followup | rebase
    text: str  # the question, or the hypothesis claim
    hypothesis_type: str | None
    normalized: str
    phase: str
    status: str
    reason: str | None
    relevance: float
    decisiveness: float
    est_cost: float
    score: float
    rank_override: int | None
    duplicate_of: int | None
    branch: str | None
    baseline_commit: str | None
    prereg_commit: str | None
    treatment_commit: str | None
    seeds_used: int
    verdict: str | None
    discovery: str | None  # JSON VerdictResult from the discovery run
    replication: str | None  # JSON VerdictResult from the merge-queue replication
    analysis: str | None
    agent_session: str | None  # the agent's own session id (e.g. Claude Code)
    created_at: str
    updated_at: str
    lever: str | None = None  # the one setting, component or method a hypothesis changes, normalized


@dataclass
class Finding:
    id: int
    project_id: int
    node_id: int
    label: str
    type: str
    claim: str
    metric: str
    effect: float
    ci_low: float
    ci_high: float
    p_value: float
    n_seeds: int
    measured_on_version: int
    merge_commit: str | None
    status: str
    provenance: str  # JSON
    created_at: str
