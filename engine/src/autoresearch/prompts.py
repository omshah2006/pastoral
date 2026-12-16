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
- Judgment is not trusted, and agent time is the budget. Many hypotheses run in parallel; your estimates only \
decide the order they run in, and each lever's track record outweighs them. Propose broadly instead of filtering \
by your own confidence, but make every hypothesis count: one sweep instead of one hypothesis per value.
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
- name its lever: the one setting, component or method it changes. Spread ideas across levers. The ledger shows \
each lever's record (tested, supported, waiting); a lever that keeps failing ranks lower, so leave it alone unless \
you have a new reason. At most 2 untested ideas per lever may wait;
- when the question is which value of a setting is best, be ONE sweep ("tuning <setting> over <values> improves \
<metric> by at least <minimum effect>"), never one hypothesis per value;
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
1. Call `lock_preregistration` first, before any edit: the claim, its type, the metric it targets, your \
prediction in words, and `expected`: for every contract metric, the change you expect (changed minus baseline, in \
the metric's units) as [low, high]. The claim must say the change improves the metric by at least the minimum \
effect, because that is what the verdict tests; put what you actually expect in the prediction and ranges. If the \
result lands inside your ranges, the platform writes the analysis and you won't be called again; outside them, \
you'll analyze it. You may require a larger minimum effect or more seeds than the contract, never less.
   If the claim is about several values of one setting, add `sweep`: a JSON config file and 2-12 conditions \
({{key: value}}). The platform runs every condition, picks the best on validation, and judges and replicates that \
one alone. Keys must already exist in the file; if the setting isn't configurable yet, make it so in step 2.
2. Make the smallest code or config change that tests the claim. Don't bundle other improvements. With a sweep \
whose keys already exist, no change is needed: stop after step 1.
3. Call `smoke_test` to check that it runs. If it fails, fix it and run it again.
4. Call `commit` with a one-line message.
You can't see results in this phase. Stop after committing.

{c}"""

    if phase == Phase.ANALYZE:
        v = ctx.verdict or {}
        prediction = (ctx.preregistration or {}).get("prediction") or "(none recorded)"
        if ctx.surprises:
            lines = [f"- {m['metric']}: expected {m['expected'][0]:+.4g} to {m['expected'][1]:+.4g}, observed "
                     + (f"{m['observed']:+.4g} ({ctx.contract.ci_level:.0%} CI {m['ci'][0]:+.4g} to {m['ci'][1]:+.4g})"
                        if m.get("observed") is not None else m.get("note", "nothing"))
                     for m in ctx.surprises]
            why = "The result fell outside your expected range:\n" + "\n".join(lines)
        else:
            why = "You gave no numeric ranges, so every result gets an analysis."
        return f"""\
Phase: analyze
Hypothesis {ctx.node}: {ctx.text}
The platform ran your committed change against baseline v{ctx.baseline_version}. Verdict: \
{v.get('verdict', '?')} ({v.get('reason', '')}).
Your pre-registered prediction: {prediction}
{why}

1. Call `get_results` for the per-seed validation values (and every setting's result, for a sweep).
2. Call `write_analysis`: what happened, why it differs from your prediction, and caveats (variance, confounds, scope).
3. If you can explain the surprise with a new testable claim, call `report_surprise` with the observation and \
that claim, phrased like any hypothesis and without naming a baseline version. A surprise is never a finding; it \
becomes a new hypothesis.
4. If the result opens a question worth its own investigation, call `propose_question` (at most 2).
You can't change code in this phase, and the verdict stands either way."""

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
