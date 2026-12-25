"""Every node is always in exactly one scientific-method phase.

Questions:   SURVEY -> [MAP ->] HYPOTHESIZE -> DONE   (a map redraw: SURVEY -> MAP -> DONE)
Hypotheses:  DESIGN -> RUN (-> RUN for more seeds) -> ANALYZE -> CONCLUDE -> DONE,
             or CONCLUDE -> DESIGN for the hypothesis's next trial

A hypothesis is a branch its agent works over one or more trials. Each trial
is one pre-registered experiment. A trial that never locked a pre-registration
or whose code failed to run goes straight from DESIGN or RUN to CONCLUDE. What
an agent may do depends on the phase it is in; ``PHASE_TOOLS`` is the single
source of truth for that.

An agent works ANALYZE only when the result fell outside its pre-registered
prediction; otherwise the platform writes the analysis. In CONCLUDE the agent
picks its next move: refine (another trial), fork a sub-hypothesis, conclude
(confirm and merge), or abandon. With no move, the platform applies the
verdict as it stands.
"""

from __future__ import annotations

from .models import NodeKind, Phase

INITIAL_PHASE: dict[NodeKind, Phase] = {
    NodeKind.QUESTION: Phase.SURVEY,
    NodeKind.HYPOTHESIS: Phase.DESIGN,
}

TRANSITIONS: dict[NodeKind, dict[Phase, frozenset[Phase]]] = {
    NodeKind.QUESTION: {
        Phase.SURVEY: frozenset({Phase.MAP, Phase.HYPOTHESIZE, Phase.JUDGE}),
        Phase.JUDGE: frozenset({Phase.DONE}),  # a round of the hypothesis tournament
        Phase.NOVELTY: frozenset({Phase.DONE}),  # only old projects' novelty searches are ever in it
        Phase.MAP: frozenset({Phase.HYPOTHESIZE, Phase.DONE}),
        Phase.HYPOTHESIZE: frozenset({Phase.DONE}),
        Phase.DONE: frozenset(),
    },
    NodeKind.HYPOTHESIS: {
        Phase.DESIGN: frozenset({Phase.RUN, Phase.CONCLUDE, Phase.DONE}),  # DONE: set aside before locking
        Phase.RUN: frozenset({Phase.RUN, Phase.ANALYZE, Phase.CONCLUDE}),
        Phase.ANALYZE: frozenset({Phase.CONCLUDE}),
        Phase.CONCLUDE: frozenset({Phase.DESIGN, Phase.DONE}),
        Phase.DONE: frozenset(),
    },
}

LITERATURE = ("search_papers", "paper_links")  # Semantic Scholar, through the engine
LEAN = "lean_check"  # compile Lean 4 against Mathlib, on this machine

# Tools an agent may call in each phase. RUN has none: the platform runs the
# frozen commit and computes the verdict while the agent waits.
PHASE_TOOLS: dict[Phase, frozenset[str]] = {
    Phase.SURVEY: frozenset({"ledger", "record_claim"}),
    Phase.MAP: frozenset({"ledger", "propose_direction", "retire_direction", "retire_idea", *LITERATURE}),
    Phase.NOVELTY: frozenset(),
    Phase.HYPOTHESIZE: frozenset({"ledger", "propose_hypothesis", *LITERATURE}),
    Phase.JUDGE: frozenset({"ledger", "judge_match", "evolve_hypothesis", "write_meta_review", *LITERATURE}),
    Phase.DESIGN: frozenset({"ledger", "lock_preregistration", "worktree_path", "smoke_test", "commit", "record_claim",
                           "abandon_hypothesis", "download", LEAN, *LITERATURE}),
    Phase.RUN: frozenset(),
    Phase.ANALYZE: frozenset({"ledger", "get_results", "write_analysis", "flag_check", "report_surprise", "propose_question",
                              "worktree_path", LEAN}),
    Phase.CONCLUDE: frozenset({"ledger", "get_results", "refine_hypothesis", "fork_hypothesis", "conclude_hypothesis",
                               "abandon_hypothesis", "record_claim", LEAN, *LITERATURE}),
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
