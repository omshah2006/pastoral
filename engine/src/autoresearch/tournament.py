"""The hypothesis tournament: which waiting hypothesis gets the next agent.

After Google's AI co-scientist (Gottweis et al., 2025). Agents' own estimates
(relevance x decisiveness / cost) are cheap to inflate and were never
compared against each other, so the queue grew and was ordered by
self-assessment. Instead, waiting hypotheses play pairwise matches, judged
by an agent that reads both claims, the ledger and the literature:

* Correctness: is the claim well posed, is its reasoning right, and can this
  project's code and evidence standard actually test it?
* Value: how far would either outcome move the research question, given
  the findings so far and each direction's record?
* Novelty: does prior work (searched on Semantic Scholar) already answer it?
* Feasibility: cost, and whether the effect clears the noise floor.

Each judgment updates both ratings (Elo, start 1200, K = 32). The engine
staffs the highest-rated hypothesis that has played at least MIN_MATCHES.

Pairing follows the co-scientist's scheduler: newcomers play first, against
opponents of similar rating, the first match against a neighbour in the
same direction (the proximity rule: similar ideas are the most informative
comparison) and later ones across directions (one global ladder). Spare
matches go to the top of the ladder, where the order matters most.

The judge also does the co-scientist's other jobs in the same round: it sets
aside a hypothesis with a fatal flaw (the reflection review), proposes an
improved hypothesis that combines what won (evolution), and keeps a short
meta-review of what keeps winning and losing, which later idea generation
reads (the feedback loop).

The queue stays bounded: ideas are asked for only while fewer than
``low_water`` are waiting, and after each round the lowest-rated
hypotheses beyond ``queue_cap`` (with enough matches to trust the rating)
are set aside. Set aside is visible and reversible; nothing is deleted.
"""

from __future__ import annotations

from typing import Iterable, Sequence

from .models import Node

START = 1200.0
K = 32.0
MIN_MATCHES = 2  # matches before a hypothesis can be staffed on its rating
TRUSTED_MATCHES = 2  # matches before a low rating can set a hypothesis aside
ROUND_MATCHES = 8  # matches per judging round (one agent call)
ROUNDS_IN_A_ROW = 2  # rounds before the best-rated idea gets an agent anyway (a backlog of newcomers)
CAP_PER_AGENT = 6  # waiting hypotheses kept per agent at once...
MIN_CAP = 12  # ...and never fewer than this
LOW_PER_AGENT = 3  # ask for new ideas when fewer than this many per agent are waiting


def expected(ra: float, rb: float) -> float:
    """The chance a hypothesis rated ra beats one rated rb."""
    return 1.0 / (1.0 + 10.0 ** ((rb - ra) / 400.0))


def update(ra: float, rb: float, score_a: float, k: float = K) -> tuple[float, float]:
    """New ratings after a match; score_a is 1 if a won, 0 if b won, 0.5 for a tie."""
    ea = expected(ra, rb)
    return ra + k * (score_a - ea), rb + k * ((1.0 - score_a) - (1.0 - ea))


def strength(elo: float) -> float:
    """Relative strength for display: 1.0 at the starting rating, x10 per 400 points."""
    return 10.0 ** ((elo - START) / 400.0)


def queue_cap(budget: int) -> int:
    return max(MIN_CAP, CAP_PER_AGENT * max(budget, 1))


def low_water(budget: int) -> int:
    return LOW_PER_AGENT * max(budget, 1)


def pairings(candidates: Sequence[Node], played: Iterable[tuple[int, int]],
             n: int = ROUND_MATCHES) -> list[tuple[Node, Node]]:
    """Up to n matches for one round. Never a pair twice in a round; a pair that has met before only when
    nothing fresh is left."""
    if len(candidates) < 2:
        return []
    met: dict[frozenset[int], int] = {}
    for a, b in played:
        key = frozenset((a, b))
        met[key] = met.get(key, 0) + 1
    games = {c.id: c.matches for c in candidates}
    chosen: list[tuple[Node, Node]] = []
    taken: set[frozenset[int]] = set()

    def best_opponent(c: Node) -> Node | None:
        def cost(o: Node) -> tuple:
            key = frozenset((c.id, o.id))
            same = o.direction_id == c.direction_id
            # A first match should be within the direction, for both sides; later ones across it.
            proximity = sum(games[x.id] == 0 and not same for x in (c, o)) + (0.5 if games[c.id] and same else 0)
            return (met.get(key, 0), proximity, abs(o.elo - c.elo), games[o.id], o.id)
        pool = [o for o in candidates if o.id != c.id and frozenset((c.id, o.id)) not in taken]
        return min(pool, key=cost) if pool else None

    def add(a: Node, b: Node) -> None:
        chosen.append((a, b))
        taken.add(frozenset((a.id, b.id)))
        games[a.id] += 1
        games[b.id] += 1

    # Newcomers first: each plays until it has MIN_MATCHES, the first against its own direction.
    for c in sorted(candidates, key=lambda c: (c.matches, -c.id)):
        while games[c.id] < MIN_MATCHES and len(chosen) < n:
            o = best_opponent(c)
            if o is None:
                break
            add(c, o)
        if len(chosen) >= n:
            return chosen
    # Then the top of the ladder: neighbours in rating, best first.
    ladder = sorted(candidates, key=lambda c: (-c.elo, c.id))
    for i, c in enumerate(ladder):
        if len(chosen) >= n:
            break
        for o in ladder[i + 1:i + 4]:
            key = frozenset((c.id, o.id))
            if key not in taken and met.get(key, 0) == 0:
                add(c, o)
                break
    return chosen


def staffable(candidates: Sequence[Node]) -> list[Node]:
    """Hypotheses whose rating can be trusted enough to staff on it, best first."""
    return sorted((c for c in candidates if c.matches >= MIN_MATCHES), key=lambda c: (-c.elo, -c.score, c.id))


def needs_round(candidates: Sequence[Node]) -> bool:
    """A round is needed while two or more hypotheses wait and one of them hasn't played enough."""
    return len(candidates) >= 2 and any(c.matches < MIN_MATCHES for c in candidates)


def to_set_aside(candidates: Sequence[Node], cap: int) -> list[Node]:
    """Hypotheses ranked beyond the cap that have lost more than they won: a trusted rating below the starting
    one. Unrated newcomers rank at the starting rating, so a winner is never set aside to make room for ideas
    nobody has judged yet."""
    if len(candidates) <= cap:
        return []
    ladder = sorted(candidates, key=lambda c: (-c.elo, -c.matches, c.id))
    return sorted((c for c in ladder[cap:] if c.matches >= TRUSTED_MATCHES and c.elo < START),
                  key=lambda c: (c.elo, c.id))

