"""Ordering the queue. Judgment only reorders work; it never removes it.

A node's base score is visible to the user: relevance x decisiveness / cost,
estimated by the agent that proposed it. Results then outweigh estimates: a
hypothesis's priority is its base score times its lever's payoff, which
falls each time an idea on that lever is tested without a win and rises with
each win. A manual rank (from dragging a node in the UI) always wins.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from .models import Node, NodeKind, Verdict

MIN_COST = 0.01  # keeps free nodes (questions) finite and first in line
IDEAS_PER_AGENT = 3  # questions the agents opened wait while this many untested ideas per agent are queued
IDEAS_PER_QUESTION = 5  # ideas a question in progress is counted as bringing


def score(relevance: float, decisiveness: float, est_cost: float) -> float:
    return relevance * decisiveness / max(est_cost, MIN_COST)


def normalize_claim(text: str) -> str:
    """Mechanical duplicate key: case, punctuation and spacing don't matter."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def normalize_lever(text: str | None) -> str | None:
    """'Ridge strength', 'ridge-strength ' and 'RIDGE STRENGTH' are one lever."""
    key = normalize_claim(text or "")
    return key or None


@dataclass(frozen=True)
class LeverRecord:
    tested: int = 0  # hypotheses on this lever that got a discovery verdict
    wins: int = 0  # ... that were supported
    queued: int = 0  # ideas on this lever still waiting

    @property
    def payoff(self) -> float:
        """(wins + 1) / (tested + 2), scaled so an untested lever is 1.0.

        A lever with no wins in 1, 3 and 11 tests drops to 0.67, 0.4 and 0.15;
        one win in one test raises it to 1.33.
        """
        return 2.0 * (self.wins + 1) / (self.tested + 2)


def lever_records(nodes: Iterable[Node]) -> dict[str, LeverRecord]:
    counts: dict[str, list[int]] = {}
    for n in nodes:
        if n.kind != NodeKind.HYPOTHESIS or not n.lever:
            continue
        c = counts.setdefault(n.lever, [0, 0, 0])
        if n.verdict:
            c[0] += 1
            c[1] += n.verdict == Verdict.SUPPORTED
        elif n.status == "queued":
            c[2] += 1
    return {lever: LeverRecord(*c) for lever, c in counts.items()}


def priority(node: Node, records: dict[str, LeverRecord]) -> float:
    record = records.get(node.lever) if node.lever else None
    return node.score * (record.payoff if record else 1.0)


def waits_for_ideas(node: Node) -> bool:
    """Questions the agents opened are idea generators, staffed on demand. The root question and the
    user's own questions never wait."""
    return node.kind == NodeKind.QUESTION and node.origin not in ("root", "user")


def needs_ideas(ready_queued: Iterable[Node], all_nodes: Iterable[Node], budget: int) -> bool:
    """Whether the queue is running low enough that a question should propose more ideas."""
    ideas = sum(n.kind == NodeKind.HYPOTHESIS for n in ready_queued)
    ideas += IDEAS_PER_QUESTION * sum(n.kind == NodeKind.QUESTION and n.status == "active" for n in all_nodes)
    return ideas < IDEAS_PER_AGENT * budget


def order(nodes: list[Node], records: dict[str, LeverRecord] | None = None) -> list[Node]:
    records = records or {}
    return sorted(
        nodes,
        key=lambda n: (
            n.rank_override is None,
            n.rank_override if n.rank_override is not None else 0,
            -priority(n, records),
            n.id,
        ),
    )
