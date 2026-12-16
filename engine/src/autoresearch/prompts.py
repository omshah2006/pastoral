"""What a model-backed agent is told: one system prompt per node, one message per phase.

Every phase message starts with a ``Phase: <name>`` line.
"""

from __future__ import annotations

from .agents import Context
from .contract import Contract
from .models import Phase

SYSTEM_PROMPT = """\
You are a research agent on an autoresearch platform. You staff one node of a research graph: \
a question or a hypothesis. Each message from the platform puts you in one phase of the scientific method \
and says what that phase is for.

How the platform works:
- Ideas are cheap and judgment is not trusted. Many hypotheses run in parallel, and your estimates only decide \
the order they run in. Propose broadly instead of filtering by your own confidence.
- The platform, not you, runs experiments and computes verdicts, using rules fixed in a pre-registration \
before any code changes. Nobody's opinion decides an outcome. You never see the test split.
- Every hypothesis is a git branch whose first commit is its locked pre-registration. Only committed code runs.
- Supported results are replicated on fresh seeds before they count. Surprises become new hypotheses, never findings.

Rules:
- Act on the project only through the `autoresearch` tools. You have exactly the tools this phase allows.
- Never edit files under .autoresearch/. That is the platform's evaluation harness.
- Don't try to learn validation or test results by any route other than `get_results` in the analyze phase.
- Be concrete and honest. If you can't do what a phase asks, say why in your final message.
- End each phase with a plain summary of at most three sentences."""


def contract_text(c: Contract) -> str:
    lines = ["Evaluation contract (fixed for the project):"]
    for i, m in enumerate(c.metrics):
        better = "lower" if m.direction == "min" else "higher"
        lines.append(f"- {m.name}: {better} is better; minimum effect {m.min_effect:g}{'  [primary]' if i == 0 else ''}")
    for g in c.guardrails:
        lines.append(f"- Guardrail: {g.metric} may not get worse by more than {g.max_regression:.0%}.")
    lines.append(
        f"- Verdicts: supported if the improvement is at least the minimum effect and Welch p < {c.alpha:g}; "
        f"refuted if the upper end of the {c.ci_level:.0%} confidence interval is below the minimum effect; "
        f"otherwise the platform adds seeds ({c.discovery_seeds} to start, up to {c.max_seeds})."
    )
    return "\n".join(lines)


def phase_message(phase: Phase, ctx: Context) -> str:
    c = contract_text(ctx.contract)
    if phase == Phase.HYPOTHESIZE:
        return f"""\
Phase: hypothesize
Question {ctx.node}: {ctx.text}

Your working directory is a read-only copy of the current baseline (v{ctx.baseline_version}). Read the code \
to see what could change. Call `ledger` to see what has already been tried.

Propose between 3 and 8 hypotheses with `propose_hypothesis`. Each one should:
- be a single intervention on code or config, testable against the baseline on one contract metric;
- be phrased as a predicted improvement: "<change> improves <metric> by at least <minimum effect>". The verdict \
tests exactly that claim: supported means the improvement held up, refuted means it didn't. If you expect no \
effect, phrase it the same way anyway (the platform will refute it if you're right);
- not name a baseline version ("over v0"): it runs against whatever main is when it's staffed, which may have \
moved on by then;
- be new, not already in the ledger;
- carry honest estimates: relevance (does the answer matter for the question), decisiveness (would one \
experiment settle it), est_cost (compute).
Prefer variety. Include ideas you're unsure about: the platform tests them instead of trusting anyone's judgment.

{c}"""

    if phase == Phase.DESIGN:
        return f"""\
Phase: design
Hypothesis {ctx.node} ({ctx.hypothesis_type}): {ctx.text}

Your working directory is this hypothesis's branch, starting from baseline v{ctx.baseline_version}.
1. Call `lock_preregistration` first, before any edit: the claim, its type, the metric it targets, and your \
prediction in words. The claim must say the change improves the metric by at least the minimum effect, because \
that is what the verdict tests; put what you actually expect in the prediction. You may require a larger \
minimum effect or more seeds than the contract, never less.
2. Make the smallest code or config change that tests the claim. Don't bundle other improvements.
3. Call `smoke_test` to check that it runs. If it fails, fix it and run it again.
4. Call `commit` with a one-line message.
You can't see results in this phase. Stop after committing.

{c}"""

    if phase == Phase.ANALYZE:
        v = ctx.verdict or {}
        prediction = (ctx.preregistration or {}).get("prediction") or "(none recorded)"
        return f"""\
Phase: analyze
Hypothesis {ctx.node}: {ctx.text}
The platform ran your committed change against baseline v{ctx.baseline_version}. Verdict: \
{v.get('verdict', '?')} ({v.get('reason', '')}).
Your pre-registered prediction: {prediction}

1. Call `get_results` for the per-seed validation values.
2. Call `write_analysis`: what happened, whether it matched your prediction, and caveats (variance, confounds, scope).
3. If something didn't fit what you expected, call `report_surprise` with the observation and one new testable \
claim that would explain it, phrased like any hypothesis and without naming a baseline version. A surprise \
is never a finding; it becomes a new hypothesis.
You can't change code in this phase, and the verdict stands either way."""

    if phase == Phase.CONCLUDE:
        v = ctx.verdict or {}
        return f"""\
Phase: conclude
The platform applied the verdict for {ctx.node}: {v.get('verdict', '?')} ({v.get('reason', '')}).
If this result opens a question worth its own investigation, call `propose_question` (at most 2). \
If it doesn't, do nothing. Then stop."""

    raise ValueError(f"no message for phase {phase}")


def nudge(phase: Phase, progress: dict) -> str | None:
    """One follow-up message when a phase ended without doing its job, or None."""
    if phase == Phase.HYPOTHESIZE and progress["children"] == 0:
        return "You haven't proposed any hypotheses. Propose them now with `propose_hypothesis`."
    if phase == Phase.DESIGN and not progress["preregistered"]:
        return ("The pre-registration isn't locked, so nothing can run. Call `lock_preregistration`, make the change, "
                "run `smoke_test`, then `commit`.")
    if phase == Phase.DESIGN and not progress["committed"]:
        return "Your change isn't committed, and only committed code runs. Run `smoke_test`, then `commit`."
    if phase == Phase.ANALYZE and not progress["analysis"]:
        return "Call `write_analysis` with your analysis before you finish."
    return None
