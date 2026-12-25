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
    MAP = "map"  # draw or redraw the research map: the directions under the root question
    NOVELTY = "novelty"  # retired: a separate search of prior work after each finding (now the hypothesis's own agent)
    HYPOTHESIZE = "hypothesize"
    DESIGN = "design"
    RUN = "run"
    ANALYZE = "analyze"
    CONCLUDE = "conclude"
    JUDGE = "judge"  # the hypothesis tournament: pairwise judgments of waiting hypotheses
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
    WITHDRAWN = "withdrawn"  # a later finding showed its check was wrong


@dataclass
class Node:
    id: int
    project_id: int
    kind: str
    label: str
    parent_id: int | None
    origin: str  # root | hypothesize | surprise | followup | rebase | fork | repair | evolve | tournament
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
    direction_id: int | None = None  # the research direction it belongs to, if the project has a map
    surprise: str | None = None  # "confirmed" or "unconfirmed" when a result fell outside its predicted range
    tested_at: str | None = None  # when its discovery test finished; orders tests for the quiet rule
    # A hypothesis is a branch its agent refines over trials, one pre-registered experiment each. The fields above
    # (prereg_commit, treatment_commit, verdict, discovery, analysis, ...) describe the current trial; earlier
    # trials are kept in the trials table.
    trial: int = 1
    trial_start: str | None = None  # the commit this trial's pre-registration sits on top of
    worktree: str | None = None  # the folder under worktrees/ it is worked in: its own, or its parent's for a fork
    novelty: str | None = None  # JSON {status, note, sources}: its agent's search of prior work, given at conclude
    # The hypothesis tournament: an Elo rating from pairwise judgments of waiting hypotheses (tournament.py).
    elo: float = 1200.0
    matches: int = 0
    start_commit: str | None = None  # a repair starts from the code that failed, not from main
    # JSON list of finding labels the idea extends or depends on. An idea that builds on none is "far": the
    # scheduler keeps some agents on far ideas so a project doesn't only mine its own findings.
    builds_on: str | None = None

    @property
    def far(self) -> bool:
        return self.kind == "hypothesis" and self.origin in ("hypothesize", "evolve") and not self.builds_on


class DirectionStatus(StrEnum):
    OPEN = "open"
    RETIRED = "retired"


@dataclass
class Direction:
    """A broad line of attack under the root question (optimization, model type, features, ...).

    Directions only decide where agents look. How many agents each one gets is decided by its results:
    findings and confirmed surprises per test.
    """

    id: int
    project_id: int
    label: str  # D1, D2, ...
    name: str
    description: str
    status: str
    origin: str  # plan | redraw | brief | user
    reason: str | None  # why it was opened, or why it was retired
    reset_at: str | None  # tests finished before this don't count toward going quiet (Run starts the count over)
    created_at: str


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
    novelty: str | None = None  # new | extends | known | contradicts, from a search of prior work
    novelty_note: str | None = None
    novelty_sources: str | None = None  # JSON: [{title, url}]
