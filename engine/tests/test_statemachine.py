import pytest

from autoresearch.models import NodeKind, Phase
from autoresearch.statemachine import INITIAL_PHASE, IllegalTransition, check_transition, tools_for


def walk(kind, phases):
    current = INITIAL_PHASE[kind]
    for nxt in phases:
        check_transition(kind, current, nxt)
        current = nxt


def test_question_path():
    walk(NodeKind.QUESTION, [Phase.HYPOTHESIZE, Phase.DONE])


def test_hypothesis_path_with_extra_seed_rounds():
    walk(NodeKind.HYPOTHESIS, [Phase.RUN, Phase.RUN, Phase.RUN, Phase.ANALYZE, Phase.CONCLUDE, Phase.DONE])


def test_a_trial_that_cannot_run_goes_straight_to_conclude():
    walk(NodeKind.HYPOTHESIS, [Phase.CONCLUDE, Phase.DONE])
    walk(NodeKind.HYPOTHESIS, [Phase.RUN, Phase.CONCLUDE, Phase.DONE])


def test_a_hypothesis_can_be_set_aside_in_design_before_anything_runs():
    walk(NodeKind.HYPOTHESIS, [Phase.DONE])


def test_conclude_can_start_the_next_trial():
    walk(NodeKind.HYPOTHESIS, [Phase.RUN, Phase.ANALYZE, Phase.CONCLUDE, Phase.DESIGN, Phase.RUN, Phase.CONCLUDE,
                               Phase.DONE])


@pytest.mark.parametrize(
    "kind,current,nxt",
    [
        (NodeKind.HYPOTHESIS, Phase.DESIGN, Phase.ANALYZE),  # can't skip running
        (NodeKind.HYPOTHESIS, Phase.ANALYZE, Phase.RUN),  # can't rerun after seeing results
        (NodeKind.HYPOTHESIS, Phase.DONE, Phase.DESIGN),
        (NodeKind.HYPOTHESIS, Phase.ANALYZE, Phase.DESIGN),  # the next trial is a move chosen in conclude
        (NodeKind.HYPOTHESIS, Phase.DESIGN, Phase.SURVEY),  # wrong kind of phase
        (NodeKind.QUESTION, Phase.SURVEY, Phase.DONE),
    ],
)
def test_illegal(kind, current, nxt):
    with pytest.raises(IllegalTransition):
        check_transition(kind, current, nxt)


def test_tools_are_phase_scoped():
    assert "commit" in tools_for(Phase.DESIGN)
    assert "commit" not in tools_for(Phase.ANALYZE)  # no editing code after seeing results
    assert "get_results" not in tools_for(Phase.DESIGN)  # no peeking before the lock
    assert tools_for(Phase.RUN) == frozenset()
    assert "propose_hypothesis" in tools_for(Phase.HYPOTHESIZE)
    assert "report_surprise" in tools_for(Phase.ANALYZE)
