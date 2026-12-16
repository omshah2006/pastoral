"""Ordering the queue. Judgment only reorders work; it never removes it.

The score is visible to the user: relevance x decisiveness / cost. Agents
supply the three estimates when they propose a node. A manual rank (from
dragging a node in the UI) always wins over the score.
"""

from __future__ import annotations

import re

from .models import Node

MIN_COST = 0.01  # keeps free nodes (questions) finite and first in line


def score(relevance: float, decisiveness: float, est_cost: float) -> float:
    return relevance * decisiveness / max(est_cost, MIN_COST)


def normalize_claim(text: str) -> str:
    """Mechanical duplicate key: case, punctuation and spacing don't matter."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def order(nodes: list[Node]) -> list[Node]:
    return sorted(
        nodes,
        key=lambda n: (
            n.rank_override is None,
            n.rank_override if n.rank_override is not None else 0,
            -n.score,
            n.id,
        ),
    )
