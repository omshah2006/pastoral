"""What agents see and what they may do.

An agent is anything with ``async work(phase, context, tools)``. The engine
creates one agent per graph node and calls it once per phase. ``AgentTools``
is the only way an agent changes platform state, and every method checks the
current phase first (see ``statemachine.PHASE_TOOLS``). The Claude Code agent
(milestone 2) reaches these same methods through an MCP server.

Agents never receive test-split numbers: results and the ledger come from
validation runs only.
"""

from __future__ import annotations

import contextlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncIterator, Callable, Protocol

from . import scheduler
from .contract import Contract
from .models import HypothesisType, Node, NodeKind, Phase
from .prereg import PROTECTED_DIR, PreregistrationError, build, prereg_path
from .statemachine import tools_for

if TYPE_CHECKING:
    from .engine import Engine, Runtime


@dataclass
class Context:
    project: str
    node: str  # label, e.g. "H3"
    kind: str
    text: str  # the question, or the hypothesis claim
    hypothesis_type: str | None
    baseline_version: int
    contract: Contract
    ledger: list[dict]
    worktree: Path | None = None  # hypotheses: their branch; questions: a read-only checkout of main
    agent_dir: Path | None = None  # where an agent may keep transcripts and config for this node
    preregistration: dict | None = None
    verdict: dict | None = None  # validation-only; set in ANALYZE and CONCLUDE
    surprises: list[dict] | None = None  # set in ANALYZE: metrics that landed outside the predicted range


class Agent(Protocol):
    async def work(self, phase: Phase, ctx: Context, tools: AgentTools) -> None: ...


MAX_FOLLOWUPS = 2  # follow-up questions one node may open


class ToolError(Exception):
    """The platform refused a tool call. The message is written for the agent."""


class AgentUnavailable(Exception):
    """The agent's model can't be reached right now (expired login, usage limit, outage).

    The engine pauses new work and re-queues the node on the next run, instead of failing it.
    """


class AgentTools:
    def __init__(self, engine: Engine, rt: Runtime, node_id: int, phase: Phase):
        self._engine = engine
        self._rt = rt
        self._node_id = node_id
        self.phase = Phase(phase)

    # -- helpers ---------------------------------------------------------

    @property
    def node(self) -> Node:
        return self._engine.store.node(self._node_id)

    def _require(self, tool: str) -> None:
        if tool not in tools_for(self.phase):
            raise ToolError(f"{tool} is not available in the {self.phase} phase")

    def _emit(self, kind: str, message: str, data: dict | None = None) -> None:
        self._engine.emit(self._rt.project_id, self._node_id, kind, message, data)

    def available(self) -> list[str]:
        return sorted(tools_for(self.phase))

    # -- platform-side helpers (not agent tools) ----------------------------

    @contextlib.asynccontextmanager
    async def serve(self) -> AsyncIterator[tuple[str, str]]:
        """Expose these tools over MCP for an agent process. Yields (url, bearer token)."""
        server = self._engine.tool_server
        await server.start()
        token = server.register(self)
        try:
            yield server.url, token
        finally:
            server.revoke(token)

    def note_session(self, session_id: str) -> None:
        self._engine.store.update_node(self._node_id, agent_session=session_id)

    def progress(self) -> dict:
        """What this node has done so far, for agents that check their own work."""
        node = self.node
        children = [n for n in self._engine.store.nodes(self._rt.project_id) if n.parent_id == node.id]
        committed = bool(node.prereg_commit) and self._rt.repo.rev(node.branch) != node.prereg_commit
        prereg = self._engine.store.prereg(node.id)
        sweep = bool(prereg and json.loads(prereg["body"]).get("sweep"))
        return {"children": len(children), "preregistered": bool(node.prereg_commit),
                "committed": committed or sweep,  # a sweep over existing settings needs no code change
                "analysis": bool(node.analysis)}

    # -- every phase -------------------------------------------------------

    def ledger(self) -> list[dict]:
        """Established findings, closed hypotheses, and literature claims."""
        self._require("ledger")
        return self._engine.ledger(self._rt)

    # -- SURVEY ------------------------------------------------------------

    def record_claim(self, claim: str, *, setting: str = "", method: str = "", effect: str = "", citation: str = "") -> None:
        self._require("record_claim")
        if not claim.strip():
            raise ToolError("claim is required")
        self._engine.store.insert_claim(
            self._rt.project_id, self._node_id, "external", claim.strip(),
            setting=setting, method=method, effect=effect, citation=citation,
        )
        self._emit("claim", f"{self.node.label} recorded a literature claim: {claim.strip()}")

    # -- HYPOTHESIZE / ANALYZE: growing the graph ---------------------------------

    def _grow(self, kind: NodeKind, origin: str, text: str, **kw: Any) -> str:
        node, original = self._engine.propose(self._rt, parent_id=self._node_id, kind=kind, origin=origin, text=text, **kw)
        return f"{node.label} (duplicate of {original.label})" if original else node.label

    def propose_hypothesis(self, claim: str, *, type: str = "improvement", relevance: float = 0.5,
                           decisiveness: float = 0.5, est_cost: float = 1.0, lever: str = "") -> str:
        self._require("propose_hypothesis")
        return self._grow(NodeKind.HYPOTHESIS, "hypothesize", claim, hypothesis_type=type,
                          relevance=relevance, decisiveness=decisiveness, est_cost=est_cost, lever=lever)

    def report_surprise(self, observation: str, *, claim: str, type: str = "improvement", relevance: float = 0.5,
                        decisiveness: float = 0.5, est_cost: float = 1.0, lever: str = "") -> str:
        """Something unexpected becomes a new queued hypothesis, never a finding."""
        self._require("report_surprise")
        label = self._grow(NodeKind.HYPOTHESIS, "surprise", claim, hypothesis_type=type,
                           relevance=relevance, decisiveness=decisiveness, est_cost=est_cost, lever=lever)
        self._emit("surprise", f"{self.node.label} noticed: {observation.strip()} -> {label}",
                   {"child": label, "observation": observation.strip()})
        return label

    def propose_question(self, question: str, *, relevance: float = 0.5, decisiveness: float = 0.5) -> str:
        self._require("propose_question")
        opened = [n for n in self._engine.store.nodes(self._rt.project_id, kind=NodeKind.QUESTION)
                  if n.parent_id == self._node_id]
        if len(opened) >= MAX_FOLLOWUPS:
            raise ToolError(f"this node already opened {MAX_FOLLOWUPS} follow-up questions "
                            f"({', '.join(n.label for n in opened)})")
        return self._grow(NodeKind.QUESTION, "followup", question, relevance=relevance,
                          decisiveness=decisiveness, est_cost=0.0)

    # -- DESIGN ------------------------------------------------------------

    def worktree_path(self) -> Path:
        self._require("worktree_path")
        return self._rt.worktrees / self.node.label

    def lock_preregistration(self, *, claim: str | None = None, type: str | None = None, metric: str | None = None,
                             min_effect: float | None = None, seeds: int | None = None,
                             est_cost: float | None = None, prediction: str = "",
                             expected: dict | None = None, sweep: dict | None = None) -> dict:
        """Write and commit the pre-registration. Must be the first commit on the branch."""
        self._require("lock_preregistration")
        node = self.node
        if node.prereg_commit:
            raise ToolError("the pre-registration is already locked")
        repo = self._rt.repo
        if repo.rev(node.branch) != node.baseline_commit:
            raise ToolError("the pre-registration must be the first commit on the branch")
        try:
            prereg = build(
                {
                    "claim": claim or node.text,
                    "type": type or node.hypothesis_type or HypothesisType.IMPROVEMENT,
                    "metric": metric,
                    "min_effect": min_effect,
                    "seeds": seeds,
                    "est_cost": node.est_cost if est_cost is None else est_cost,
                    "prediction": prediction,
                    "expected": expected,
                    "sweep": sweep,
                },
                label=node.label,
                contract=self._rt.contract,
            )
        except PreregistrationError as e:
            raise ToolError(str(e)) from None
        wt = self._rt.worktrees / node.label
        rel = prereg_path(node.label)
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        (wt / rel).write_text(prereg.canonical_json())
        sha = repo.commit_paths(wt, f"{node.label}: pre-register\n\n{prereg.claim}", [rel])
        self._engine.store.save_prereg(node.id, prereg.canonical_json(), prereg.sha256(), sha)
        self._engine.store.update_node(node.id, prereg_commit=sha, hypothesis_type=prereg.type)
        sweep = f", a sweep of {len(prereg.sweep['conditions'])} settings" if prereg.sweep else ""
        self._emit("preregistered", f"{node.label} locked its pre-registration ({prereg.metric}, "
                   f"min effect {prereg.min_effect:g}, {prereg.seeds} seeds{sweep})", json.loads(prereg.canonical_json()))
        return {"commit": sha, "sha256": prereg.sha256(), **json.loads(prereg.canonical_json())}

    async def smoke_test(self) -> dict:
        """Run the working tree once. Reports whether it ran, never metrics."""
        self._require("smoke_test")
        ok, tail = await self._engine.smoke_test(self._rt, self._rt.worktrees / self.node.label)
        self._emit("smoke_test", f"{self.node.label} smoke test {'passed' if ok else 'failed'}")
        return {"ran": ok, "log_tail": "" if ok else tail}

    def commit(self, message: str) -> str:
        """Commit every change in the worktree. ``.autoresearch/`` is off limits."""
        self._require("commit")
        node = self.node
        if not node.prereg_commit:
            raise ToolError("lock the pre-registration before committing changes")
        repo, wt = self._rt.repo, self._rt.worktrees / node.label
        staged = repo.stage_all(wt)
        protected = [p for p in staged if p.startswith(PROTECTED_DIR)]
        if protected:
            repo.unstage_all(wt)
            raise ToolError(f"commits may not modify {PROTECTED_DIR} (tried: {', '.join(protected)})")
        if not staged:
            raise ToolError("nothing to commit")
        sha = repo.commit_staged(wt, message)
        self._emit("commit", f"{node.label} committed {sha[:8]}: {message.splitlines()[0]}")
        return sha

    # -- ANALYZE -----------------------------------------------------------

    def get_results(self) -> dict:
        """Validation results for this hypothesis: per-seed values and the verdict."""
        self._require("get_results")
        node = self.node
        if not node.discovery:
            raise ToolError("no results yet")
        store = self._engine.store
        seeds = list(range(node.seeds_used))
        treatment, _ = store.values(node.treatment_commit, seeds, "val")
        baseline, _ = store.values(node.baseline_commit, seeds, "val")
        verdict = json.loads(node.discovery)
        results = {"split": "val", "seeds": seeds, "treatment": treatment, "baseline": baseline,
                   "verdict": {k: v for k, v in verdict.items() if k not in ("sweep", "prediction")}}
        if verdict.get("prediction"):
            results["prediction"] = verdict["prediction"]  # each metric's change against the predicted range
        if verdict.get("sweep"):
            results["sweep"] = verdict["sweep"]  # every setting's validation result; only the best was judged
        return results

    def write_analysis(self, text: str) -> None:
        self._require("write_analysis")
        self._engine.store.update_node(self._node_id, analysis=text.strip())


# -- a deterministic agent for tests and the demo ------------------------------

Edit = Callable[[Path], None]


def replace_in(path: str, old: str, new: str) -> Edit:
    """An edit that replaces one exact string in a file, like an agent's Edit tool."""

    def edit(worktree: Path) -> None:
        target = worktree / path
        text = target.read_text()
        if old not in text:
            raise ValueError(f"{old!r} not found in {path}")
        target.write_text(text.replace(old, new, 1))

    return edit


def chain(*edits: Edit) -> Edit:
    def edit(worktree: Path) -> None:
        for e in edits:
            e(worktree)

    return edit


@dataclass
class ScriptedHypothesis:
    claim: str
    edit: Edit | None  # None: no code change (a sweep over settings the config already has)
    type: str = "improvement"
    relevance: float = 0.5
    decisiveness: float = 0.5
    est_cost: float = 0.01
    prediction: str = ""
    lever: str = ""
    expected: dict | None = None  # numeric prediction; without one, every result counts as a surprise
    sweep: dict | None = None
    surprise: tuple[str, ScriptedHypothesis] | None = None  # (observation, new hypothesis)
    surprise_when: str | None = None  # verdict that triggers it; None means always
    followups: list[ScriptedQuestion] = field(default_factory=list)
    followup_when: str = "supported"


@dataclass
class ScriptedQuestion:
    text: str
    hypotheses: list[ScriptedHypothesis]
    relevance: float = 0.8
    decisiveness: float = 0.5


class ScriptedAgent:
    """Follows a fixed script, looked up by question text or hypothesis claim."""

    def __init__(self, questions: list[ScriptedQuestion]):
        self.questions: dict[str, ScriptedQuestion] = {}
        self.plans: dict[str, ScriptedHypothesis] = {}
        self.seen: list[tuple[str, str, dict]] = []  # (node, phase, what the agent received)
        for q in questions:
            self._register_question(q)

    def _register_question(self, q: ScriptedQuestion) -> None:
        self.questions[scheduler.normalize_claim(q.text)] = q
        for h in q.hypotheses:
            self._register_plan(h)

    def _register_plan(self, h: ScriptedHypothesis) -> None:
        self.plans.setdefault(scheduler.normalize_claim(h.claim), h)  # duplicates never run; first wins
        if h.surprise:
            self._register_plan(h.surprise[1])
        for q in h.followups:
            self._register_question(q)

    async def work(self, phase: Phase, ctx: Context, tools: AgentTools) -> None:
        if phase == Phase.SURVEY:
            return
        if phase == Phase.HYPOTHESIZE:
            q = self.questions.get(scheduler.normalize_claim(ctx.text))
            for h in q.hypotheses if q else ():  # a question outside the script (one the user asked) gets none
                tools.propose_hypothesis(h.claim, type=h.type, relevance=h.relevance,
                                         decisiveness=h.decisiveness, est_cost=h.est_cost, lever=h.lever)
            return

        plan = self.plans[scheduler.normalize_claim(ctx.text)]
        if phase == Phase.DESIGN:
            tools.lock_preregistration(claim=plan.claim, type=plan.type, est_cost=plan.est_cost, prediction=plan.prediction,
                                       expected=plan.expected, sweep=plan.sweep)
            if plan.edit is not None:
                plan.edit(tools.worktree_path())
                tools.commit(f"{ctx.node}: {plan.claim}")
        elif phase == Phase.ANALYZE:
            results = tools.get_results()
            self.seen.append((ctx.node, str(phase), results))
            v = results["verdict"]
            tools.write_analysis(f"{v['verdict']}: {v['reason']}")
            if plan.surprise and (plan.surprise_when is None or v["verdict"] == plan.surprise_when):
                observation, h = plan.surprise
                tools.report_surprise(observation, claim=h.claim, type=h.type, relevance=h.relevance,
                                      decisiveness=h.decisiveness, est_cost=h.est_cost, lever=h.lever)
            if v["verdict"] == plan.followup_when:
                for q in plan.followups:
                    tools.propose_question(q.text, relevance=q.relevance, decisiveness=q.decisiveness)
