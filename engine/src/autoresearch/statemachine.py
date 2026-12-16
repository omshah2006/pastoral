"""Every node is always in exactly one scientific-method phase.

Questions:   SURVEY -> HYPOTHESIZE -> DONE
Hypotheses:  DESIGN -> RUN (-> RUN for more seeds) -> ANALYZE -> CONCLUDE -> DONE

A hypothesis can also end early (DESIGN or RUN -> DONE) when it never locked a
pre-registration or its code failed to run. What an agent may do depends on
the phase it is in; ``PHASE_TOOLS`` is the single source of truth for that.

An agent works ANALYZE only when the result fell outside its pre-registered
prediction; otherwise the platform writes the analysis. CONCLUDE is the
platform applying the verdict, with no agent.
"""

from __future__ import annotations

from .models import NodeKind, Phase

INITIAL_PHASE: dict[NodeKind, Phase] = {
    NodeKind.QUESTION: Phase.SURVEY,
    NodeKind.HYPOTHESIS: Phase.DESIGN,
}

TRANSITIONS: dict[NodeKind, dict[Phase, frozenset[Phase]]] = {
    NodeKind.QUESTION: {
        Phase.SURVEY: frozenset({Phase.HYPOTHESIZE}),
        Phase.HYPOTHESIZE: frozenset({Phase.DONE}),
        Phase.DONE: frozenset(),
    },
    NodeKind.HYPOTHESIS: {
        Phase.DESIGN: frozenset({Phase.RUN, Phase.DONE}),
        Phase.RUN: frozenset({Phase.RUN, Phase.ANALYZE, Phase.DONE}),
        Phase.ANALYZE: frozenset({Phase.CONCLUDE}),
        Phase.CONCLUDE: frozenset({Phase.DONE}),
        Phase.DONE: frozenset(),
    },
}

# Tools an agent may call in each phase. RUN has none: the platform runs the
# frozen commit and computes the verdict while the agent waits.
PHASE_TOOLS: dict[Phase, frozenset[str]] = {
    Phase.SURVEY: frozenset({"ledger", "record_claim"}),
    Phase.HYPOTHESIZE: frozenset({"ledger", "propose_hypothesis"}),
    Phase.DESIGN: frozenset({"ledger", "lock_preregistration", "worktree_path", "smoke_test", "commit"}),
    Phase.RUN: frozenset(),
    Phase.ANALYZE: frozenset({"ledger", "get_results", "write_analysis", "report_surprise", "propose_question",
                              "worktree_path"}),
    Phase.CONCLUDE: frozenset(),
    Phase.DONE: frozenset(),
}


class IllegalTransition(Exception):
    pass


def check_transition(kind: str, current: str, nxt: str) -> None:
    allowed = TRANSITIONS[NodeKind(kind)].get(Phase(current))
    if allowed is None or Phase(nxt) not in allowed:
        raise IllegalTransition(f"a {kind} node cannot move from {current} to {nxt}")


def tools_for(phase: str) -> frozenset[str]:
    return PHASE_TOOLS[Phase(phase)]
