"""Ordering the queue. Judgment only reorders work; it never removes it.

A node's base score is visible to the user: relevance x decisiveness / cost,
estimated by the agent that proposed it. Results then outweigh estimates: a
hypothesis's priority is its base score times its lever's payoff, which
falls each time an idea on that lever is tested without a win and rises with
each win. A manual rank (from dragging a node in the UI) always wins.

When the project has a research map, results also decide which direction the
next agent works on. Each test earns its direction a reward: 1 for a finding
(it replicated), 0.5 for a confirmed surprise (a result outside its predicted
range that showed up again on fresh seeds), 0 otherwise. The engine samples
each open direction's payoff from Beta(1 + reward, 1 + tests - reward)
(Thompson sampling) and staffs the direction with the highest draw, so
untried directions get tried, directions that pay off get more agents, and
none is starved by chance. Agent estimates only order ideas within a
direction. A direction goes quiet after QUIET_AFTER tests in a row that
earned nothing.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Iterable

from .models import Direction, DirectionStatus, Node, NodeKind, Status, Verdict

MIN_COST = 0.01  # keeps free nodes (questions) finite and first in line
IDEAS_PER_AGENT = 3  # questions the agents opened wait while this many untested ideas per agent are queued
IDEAS_PER_QUESTION = 5  # ideas a question in progress is counted as bringing


def far_slots(budget: int) -> int:
    """Agents kept on far ideas (ones that build on no finding): about one in three, none with a single agent."""
    return (max(budget, 0) + 1) // 3
QUIET_AFTER = 5  # tests in a row with no finding and no confirmed surprise before a direction goes quiet
SURPRISE_REWARD = 0.5  # a confirmed surprise is worth half a finding
# A map redraw adds at most this many directions, and won't take the map past this many open ones: redraws come
# after every finding, and without a cap each adds a few until nobody can staff them all.
REDRAW_NEW_DIRECTIONS = 2
MAX_OPEN_DIRECTIONS = 12
NEVER_WAIT = ("root", "user", "redraw", "ideas", "novelty")  # questions staffed even when ideas are plentiful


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
    """Follow-up questions the agents opened are idea generators, staffed on demand. The root question, the
    user's own questions, map redraws, a direction's own request for ideas and novelty checks never wait."""
    return node.kind == NodeKind.QUESTION and node.origin not in NEVER_WAIT


# -- the research map -----------------------------------------------------------------

FINAL = (Status.MERGED, Status.CLOSED, Status.PARKED, Status.REVERTED)


def reward(node: Node) -> float:
    """What one finished test earned its direction."""
    if node.status == Status.MERGED:
        return 1.0
    return SURPRISE_REWARD if node.surprise == "confirmed" else 0.0


@dataclass(frozen=True)
class DirectionRecord:
    tests: int = 0  # finished tests (a supported result counts once its replication is decided)
    findings: int = 0
    surprises: int = 0  # confirmed surprises on tests that didn't become findings
    reward: float = 0.0
    dry: int = 0  # tests in a row, most recent last, that earned nothing (since the last reset)
    queued: int = 0  # hypotheses waiting
    pending: int = 0  # hypotheses being tested or waiting to replicate
    exhausted: bool = False  # its last request for ideas came back empty

    @property
    def quiet(self) -> bool:
        return self.exhausted or self.dry >= QUIET_AFTER

    @property
    def mean(self) -> float:
        """Expected payoff per test: the mean of Beta(1 + reward, 1 + tests - reward)."""
        return (1.0 + self.reward) / (2.0 + self.tests)

    def sample(self, rng: random.Random) -> float:
        return rng.betavariate(1.0 + self.reward, 1.0 + max(self.tests - self.reward, 0.0))


def direction_records(directions: Iterable[Direction], nodes: Iterable[Node]) -> dict[int, DirectionRecord]:
    nodes = list(nodes)
    out: dict[int, DirectionRecord] = {}
    for d in directions:
        mine = [n for n in nodes if n.direction_id == d.id]
        hyps = [n for n in mine if n.kind == NodeKind.HYPOTHESIS]
        tests = sorted((n for n in hyps if n.tested_at and n.status in FINAL), key=lambda n: (n.tested_at, n.id))
        dry = 0
        for n in tests:
            if d.reset_at and n.tested_at < d.reset_at:
                continue
            dry = 0 if reward(n) > 0 else dry + 1
        asks = [n for n in mine if n.kind == NodeKind.QUESTION and n.origin == "ideas" and n.status == Status.DONE]
        exhausted = bool(asks) and not any(n.parent_id == asks[-1].id and n.status != Status.DUPLICATE for n in hyps)
        out[d.id] = DirectionRecord(
            tests=len(tests),
            findings=sum(n.status == Status.MERGED for n in tests),
            surprises=sum(n.status != Status.MERGED and n.surprise == "confirmed" for n in tests),
            reward=sum(reward(n) for n in tests),
            dry=dry,
            queued=sum(n.status == Status.QUEUED for n in hyps),
            pending=sum(n.status in (Status.ACTIVE, Status.AWAITING_MERGE) for n in hyps),
            exhausted=exhausted and not any(n.status in (Status.QUEUED, Status.ACTIVE) for n in mine),
        )
    return out


def pick_directions(directions: Iterable[Direction], records: dict[int, DirectionRecord],
                    rng: random.Random) -> list[Direction]:
    """Open, non-quiet directions in the order to try them: highest Thompson draw first."""
    live = [d for d in directions if d.status == DirectionStatus.OPEN and not records[d.id].quiet]
    draws = {d.id: records[d.id].sample(rng) for d in live}
    return sorted(live, key=lambda d: (-draws[d.id], d.id))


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
