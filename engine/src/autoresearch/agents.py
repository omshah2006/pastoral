"""What agents see and what they may do.

An agent is anything with ``async work(phase, context, tools)``. The engine
creates one agent per staffed node and calls it once per phase. An agent that
forks a sub-hypothesis and works it itself carries on in the same session:
the agent is the worker, the hypothesis is the unit of work. ``AgentTools``
is the only way an agent changes platform state, and every method checks the
current phase first (see ``statemachine.PHASE_TOOLS``). The Claude Code agent
(milestone 2) reaches these same methods through an MCP server.

Agents never receive test-split numbers: results and the ledger come from
validation runs only.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, AsyncIterator, Callable, Protocol

from . import scheduler
from .contract import Contract
from .fetch import FetchError, fetch
from .models import DirectionStatus, FindingStatus, HypothesisType, Node, NodeKind, Phase, Status
from .lean import LeanUnavailable
from .literature import LiteratureError
from .jobs import MANIFEST
from .prereg import PROTECTED_DIR, PreregistrationError, _json_file, build, prereg_path
from .statemachine import tools_for

if TYPE_CHECKING:
    from .engine import Engine, Runtime


NOVELTY_LABELS = ("new", "extends", "known", "contradicts")


def novelty_label(status: str, note: str, sources: list | None) -> dict:
    """A checked label from a search of prior work: new, extends (prior work), known (already reported) or
    contradicts. Raises ToolError, written for the agent."""
    if status not in NOVELTY_LABELS:
        raise ToolError(f"novelty must be one of {', '.join(NOVELTY_LABELS)}")
    note = " ".join(str(note).split())
    if not note:
        raise ToolError("say in novelty_note what you searched for and what the closest prior work shows")
    cleaned = []
    for src in sources or []:
        if not isinstance(src, dict) or not str(src.get("title") or "").strip():
            raise ToolError("each source needs a title (and a url if it has one)")
        cleaned.append({"title": str(src["title"]).strip()[:300], "url": str(src.get("url") or "").strip()[:1000]})
    if status != "new" and not cleaned:
        raise ToolError(f"'{status}' rests on prior work: list it in sources")
    return {"status": status, "note": note[:2000], "sources": cleaned[:20]}


NOVELTY_SAID = {"new": "looks new: no prior work found reporting it", "extends": "extends prior work",
                "known": "is already known", "contradicts": "contradicts prior work"}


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
    directions: list[dict] = field(default_factory=list)  # the open directions of the research map
    direction: dict | None = None  # the direction this node belongs to, if any
    origin: str = ""  # root | user | followup | ideas | redraw | hypothesize | surprise | rebase | fork
    background: str = ""  # what the project's lead found before Start (its brief's background and sources)
    compute: str = ""  # where runs go and what machines a manifest may ask for (Design)
    trial: int = 1  # hypotheses: which trial this is
    trials: list[dict] = field(default_factory=list)  # hypotheses: earlier trials, oldest first
    children: list[dict] = field(default_factory=list)  # hypotheses: sub-hypotheses forked from this one
    parent: str | None = None  # a sub-hypothesis: the hypothesis it merges back into
    problem: str | None = None  # set in CONCLUDE when the trial couldn't run
    flagged: str | None = None  # set in CONCLUDE when the analysis flagged the check as flawed
    meta_review: str = ""  # the tournament's summary of what keeps winning and losing
    repair: dict | None = None  # a repair: {from, problem, discovery} of the hypothesis whose runs broke
    matches: list[dict] = field(default_factory=list)  # JUDGE: this round's pairs, each {a, b} with both cards
    standings: list[dict] = field(default_factory=list)  # JUDGE: waiting hypotheses' ratings so far


class Agent(Protocol):
    async def work(self, phase: Phase, ctx: Context, tools: AgentTools) -> None: ...


MAX_FOLLOWUPS = 2  # follow-up questions one node may open


class ToolError(Exception):
    """The platform refused a tool call. The message is written for the agent."""


class AgentUnavailable(Exception):
    """The agent's model can't be reached right now (expired login, usage limit, outage).

    The engine pauses new work and re-queues the node on the next run, instead of failing it.
    """


# Error text that means "try again later" (a usage or credit limit, a lost login, no network), not "this node
# failed". Each provider adds its own; these are shared. Claude's subscription limit reads "You've hit your 5-hour
# limit · resets 8:30pm", which says neither "usage limit" nor "limit reached".
UNAVAILABLE_MARKERS = (
    "usage limit", "rate limit", "limit reached", "rate_limit", "quota", "overloaded",
    "hit your limit", "hit your 5-hour limit", "hit your weekly limit", "you've hit your", "you have hit your",
    "out of credits", "credit balance", "insufficient credits", "insufficient_quota", "billing",
    "can't reach the api server", "cannot reach the api server", "enotfound", "econnrefused", "econnreset",
    "etimedout", "network error", "connection error", "getaddrinfo",
)


def is_unavailable(detail: str, extra: tuple[str, ...] = ()) -> bool:
    text = detail.lower().replace("\u2019", "'")
    return any(m in text for m in (*UNAVAILABLE_MARKERS, *extra))


class AgentTools:
    def __init__(self, engine: Engine, rt: Runtime, node_id: int, phase: Phase):
        self._engine = engine
        self._rt = rt
        self._node_id = node_id
        self.phase = Phase(phase)
        self.flagged: str | None = None  # set in ANALYZE when the check itself is flawed
        self.move: tuple[str, str] | None = None  # set in CONCLUDE: (refine | conclude | abandon, reason)
        self.self_fork: str | None = None  # set in CONCLUDE: a sub-hypothesis this agent works on next
        self.forks: list[str] = []  # set in CONCLUDE: sub-hypotheses forked this call
        self.busy = 0  # platform tool calls in progress: a long smoke test or Lean check isn't a stalled agent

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
        body = json.loads(prereg["body"]) if prereg else {}
        no_change_needed = bool(body.get("sweep") or body.get("check"))  # conditions written into an existing config
        return {"children": len(children), "preregistered": bool(node.prereg_commit),
                "committed": committed or no_change_needed, "analysis": bool(node.analysis),
                "supported": node.verdict == "supported" and not self.flagged,
                "needs_novelty": self._engine.needs_novelty(self._rt, node),
                "moved": bool(self.move or self.self_fork or self.forks),
                "judged": sum(m["round_id"] == node.id for m in self._engine.store.matches(self._rt.project_id)),
                "pairs": len(self._engine._rounds.get(node.id, []))}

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

    def _direction(self, label: str | None) -> int | None:
        """The direction a new node belongs to. With a research map every hypothesis needs one: the one named, or
        else this node's own. Without a map there is none."""
        store, pid = self._engine.store, self._rt.project_id
        open_ = store.directions(pid, status=DirectionStatus.OPEN)
        if not store.directions(pid):
            return None
        label = (label or "").strip()
        if not label:
            own = self.node.direction_id
            if own is not None and any(d.id == own for d in open_):
                return own
            options = ", ".join(f"{d.label} ({d.name})" for d in open_) or "none are open"
            raise ToolError(f"name the direction this belongs to; open directions: {options}")
        match = next((d for d in open_ if d.label == label.upper()), None)
        if match is None:
            options = ", ".join(f"{d.label} ({d.name})" for d in open_) or "none are open"
            raise ToolError(f"{label!r} is not an open direction; choose one of: {options}")
        return match.id

    def propose_hypothesis(self, claim: str, *, type: str = "improvement", relevance: float = 0.5,
                           decisiveness: float = 0.5, est_cost: float = 1.0, lever: str = "",
                           direction: str = "", builds_on: list | None = None) -> str:
        self._require("propose_hypothesis")
        return self._grow(NodeKind.HYPOTHESIS, "hypothesize", claim, hypothesis_type=type,
                          relevance=relevance, decisiveness=decisiveness, est_cost=est_cost, lever=lever,
                          direction_id=self._direction(direction), builds_on=builds_on)

    # -- MAP -----------------------------------------------------------------

    def propose_direction(self, name: str, *, description: str = "") -> str:
        """Open a direction: a broad line of attack under the root question."""
        self._require("propose_direction")
        origin = "redraw" if self.node.origin == "redraw" else "plan"
        return self._engine.add_direction(self._rt.project_id, name, description, origin=origin,
                                          reason=f"opened by {self.node.label}").label

    def retire_direction(self, direction: str, *, reason: str) -> str:
        self._require("retire_direction")
        return self._engine.retire_direction(self._rt.project_id, direction, reason).label

    def retire_idea(self, hypothesis: str, *, reason: str) -> None:
        self._require("retire_idea")
        self._engine.retire_idea(self._rt.project_id, hypothesis, reason)

    def report_surprise(self, observation: str, *, claim: str, type: str = "improvement", relevance: float = 0.5,
                        decisiveness: float = 0.5, est_cost: float = 1.0, lever: str = "", direction: str = "") -> str:
        """Something unexpected becomes a new queued hypothesis, never a finding."""
        self._require("report_surprise")
        label = self._grow(NodeKind.HYPOTHESIS, "surprise", claim, hypothesis_type=type,
                           relevance=relevance, decisiveness=decisiveness, est_cost=est_cost, lever=lever,
                           direction_id=self._direction(direction))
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
                          decisiveness=decisiveness, est_cost=0.0, direction_id=self.node.direction_id)

    # -- literature (Semantic Scholar, with the engine's key) --------------------

    async def search_papers(self, query: str, *, limit: int = 10, year: str = "") -> list[dict]:
        self._require("search_papers")
        try:
            return await self._engine.literature.search(query, limit=limit, year=year)
        except LiteratureError as e:
            raise ToolError(str(e)) from None

    async def paper_links(self, paper_id: str, *, direction: str = "citations", limit: int = 15) -> list[dict]:
        self._require("paper_links")
        try:
            return await self._engine.literature.links(paper_id, direction=direction, limit=limit)
        except LiteratureError as e:
            raise ToolError(str(e)) from None

    # -- JUDGE (the hypothesis tournament) ----------------------------------------

    def judge_match(self, a: str, b: str, *, winner: str, rationale: str, flaw_a: str = "", flaw_b: str = "") -> dict:
        self._require("judge_match")
        return self._engine.record_match(self._rt, self._node_id, a, b, winner, rationale,
                                         {a: flaw_a, b: flaw_b})

    def evolve_hypothesis(self, claim: str, *, parents: list[str], type: str = "improvement", lever: str = "",
                          direction: str = "", relevance: float = 0.5, decisiveness: float = 0.5,
                          est_cost: float = 1.0, builds_on: list | None = None) -> str:
        self._require("evolve_hypothesis")
        kw = dict(hypothesis_type=type, relevance=relevance, decisiveness=decisiveness, est_cost=est_cost,
                  lever=lever, builds_on=builds_on)
        if direction:
            kw["direction_id"] = self._direction(direction)
        return self._engine.evolve(self._rt, self._node_id, claim, list(parents), **kw)

    def write_meta_review(self, text: str) -> None:
        self._require("write_meta_review")
        text = str(text).strip()
        if not text:
            raise ToolError("text is required")
        self._engine.store.set_meta_review(self._rt.project_id, text[:4000])
        self._emit("meta_review", f"{self.node.label} updated the meta-review: {text[:300]}")

    # -- DESIGN ------------------------------------------------------------

    def worktree_path(self) -> Path:
        self._require("worktree_path")
        return self._engine.worktree(self._rt, self.node)

    def lock_preregistration(self, *, claim: str | None = None, type: str | None = None, metric: str | None = None,
                             min_effect: float | None = None, seeds: int | None = None,
                             est_cost: float | None = None, prediction: str = "",
                             expected: dict | None = None, sweep: dict | None = None,
                             check: dict | None = None, invalidates: list | None = None,
                             evidence: str | None = None, resources: dict | None = None) -> dict:
        """Write and commit the pre-registration (and the machine it asks for). Must be the first commit on the
        branch."""
        if self.move:
            raise ToolError(f"you set {self.node.label} aside, so this trial won't run; there is nothing to lock")
        self._require("lock_preregistration")
        node = self.node
        if node.prereg_commit:
            raise ToolError("the pre-registration is already locked")
        repo = self._rt.repo
        if repo.rev(node.branch) != (node.trial_start or node.baseline_commit):
            raise ToolError("the pre-registration must be the first commit of the trial")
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
                    "check": check,
                    "invalidates": invalidates,
                    "evidence": evidence,
                },
                label=node.label,
                contract=self._rt.contract,
            )
        except PreregistrationError as e:
            raise ToolError(str(e)) from None
        for label in prereg.invalidates:
            try:
                target = self._engine.store.finding_by_label(self._rt.project_id, label)
            except KeyError:
                raise ToolError(f"invalidates names {label}, but there is no finding {label}") from None
            if target.status != FindingStatus.ESTABLISHED:
                raise ToolError(f"invalidates names {label}, which is already {target.status}")
        machine = ""
        if resources is not None:
            check_resources = getattr(self._engine.backend, "check_resources", None)
            if check_resources is None:
                raise ToolError("this platform runs every trial on the same machine; leave out resources")
            try:
                machine = check_resources(resources)
            except ValueError as e:
                raise ToolError(str(e)) from None
        wt = self._engine.worktree(self._rt, node)
        rel = prereg_path(node.label, node.trial)
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        (wt / rel).write_text(prereg.canonical_json())
        paths = [rel]
        if resources is not None:
            manifest_path = wt / MANIFEST
            manifest = json.loads(manifest_path.read_text())
            manifest["resources"] = resources
            manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
            paths.append(MANIFEST)
        what = "pre-register" if node.trial == 1 else f"pre-register trial {node.trial}"
        sha = repo.commit_paths(wt, f"{node.label}: {what}\n\n{prereg.claim}", paths)
        self._engine.store.save_prereg(node.id, prereg.canonical_json(), prereg.sha256(), sha)
        self._engine.store.update_node(node.id, prereg_commit=sha, hypothesis_type=prereg.type)
        sweep = f", a sweep of {len(prereg.sweep['conditions'])} settings" if prereg.sweep else ""
        how = {"comparison": "a comparison against a control on ", "computation": "a computation check, "}.get(prereg.kind, "")
        trial = f" for trial {node.trial}" if node.trial > 1 else ""
        self._emit("preregistered", f"{node.label} locked its pre-registration{trial} ({how}{prereg.metric}, "
                   f"min effect {prereg.min_effect:g}, {prereg.runs_text()}{sweep}{f', on {machine}' if machine else ''})",
                   json.loads(prereg.canonical_json()) | {"trial": node.trial}
                   | ({"resources": resources, "machine": machine} if machine else {}))
        return {"commit": sha, "sha256": prereg.sha256(), **json.loads(prereg.canonical_json())}

    async def smoke_test(self, config: str | None = None) -> dict:
        """Run the working tree once. Reports whether it ran, never metrics."""
        self._require("smoke_test")
        tree = self._engine.worktree(self._rt, self.node)
        if config:
            try:
                config = _json_file(config, "config")
            except PreregistrationError as e:
                raise ToolError(str(e)) from None
            if not (tree / config).is_file():
                raise ToolError(f"there is no {config} in the working tree")
        ok, tail = await self._engine.smoke_test(self._rt, tree, config)
        self._emit("smoke_test", f"{self.node.label} smoke test {'passed' if ok else 'failed'}")
        return {"ran": ok, "log_tail": "" if ok else tail}

    async def lean_check(self, file: str = "", code: str = "", theorem: str = "", statement: str = "",
                         opens: list | None = None) -> dict:
        """Compile Lean 4 (with Mathlib) on this machine and report Lean's messages; optionally check a theorem."""
        self._require("lean_check")
        if bool(file) == bool(code):
            raise ToolError("pass either file (a .lean file in your working tree) or code (Lean source), not both")
        if statement and not theorem:
            raise ToolError("statement needs theorem: the name of the theorem that should prove it")
        name = "snippet.lean"
        if file:
            try:
                tree = self._engine.worktree(self._rt, self.node).resolve()
            except Exception:  # noqa: BLE001 - a phase with no working tree
                raise ToolError("this phase has no working tree; pass the Lean source as code") from None
            path = (tree / file).resolve()
            if path.suffix != ".lean" or not path.is_relative_to(tree) or not path.is_file():
                raise ToolError(f"there is no .lean file {file!r} in the working tree")
            code, name = path.read_text(), file
        try:
            result = await self._engine.lean.check(code, name=name, theorem=theorem or None,
                                                   statement=statement or None, opens=tuple(opens or ()))
        except LeanUnavailable as e:
            raise ToolError(str(e)) from None
        self._emit("lean_check", f"{self.node.label} Lean check {'passed' if result.ok else 'failed'}: "
                                 f"{result.summary}", {"file": name, "theorem": theorem or None, "ok": result.ok})
        return result.to_dict()

    async def download(self, url: str, *, path: str = "", sha256: str = "", unpack: bool = False) -> dict:
        """Fetch a public file into the worktree's data/ folder, recorded with its SHA-256 in data/SOURCES.json."""
        self._require("download")
        tree = self._engine.worktree(self._rt, self.node)
        try:
            got = await asyncio.to_thread(fetch, tree, url, path=path, sha256=sha256, unpack=unpack)
        except FetchError as e:
            raise ToolError(str(e)) from None
        self._emit("download", f"{self.node.label} downloaded {got['path']} ({got['bytes'] / 1e6:.1f} MB) from {url}",
                   {"url": url, "path": got["path"], "sha256": got["sha256"], "bytes": got["bytes"]})
        return got

    def commit(self, message: str) -> str:
        """Commit every change in the worktree. ``.autoresearch/`` is off limits."""
        self._require("commit")
        node = self.node
        if not node.prereg_commit:
            raise ToolError("lock the pre-registration before committing changes")
        repo, wt = self._rt.repo, self._engine.worktree(self._rt, node)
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
        verdict = json.loads(node.discovery)
        arms = verdict.get("arms")
        t_commit, b_commit = (arms["treatment"], arms["control"]) if arms else (node.treatment_commit, node.baseline_commit)
        treatment, _ = store.values(t_commit, seeds, "val")
        baseline, _ = store.values(b_commit, seeds, "val")
        results = {"split": "val", "seeds": seeds, "treatment": treatment, "baseline": baseline,
                   "verdict": {k: v for k, v in verdict.items() if k not in ("sweep", "prediction", "arms")}}
        if arms:
            results["baseline_is"] = ("the control condition" if verdict["check"]["kind"] == "comparison"
                                      else "the same runs (a computation has no control)")
        if verdict.get("prediction"):
            results["prediction"] = verdict["prediction"]  # each metric's change against the predicted range
        if verdict.get("sweep"):
            results["sweep"] = verdict["sweep"]  # every setting's validation result; only the best was judged
        return results

    def write_analysis(self, text: str) -> None:
        self._require("write_analysis")
        self._engine.store.update_node(self._node_id, analysis=text.strip())

    def flag_check(self, reason: str) -> str:
        """The check passed or failed for a reason other than the claim: the result says nothing about it."""
        self._require("flag_check")
        if not reason.strip():
            raise ToolError("say what is wrong with the check: a bug, a trivial case, a leak, a vacuous measure")
        self.flagged = reason.strip()
        self._emit("check_flagged", f"{self.node.label}: the check is flawed: {self.flagged}")
        return "flagged: this result won't replicate or become a finding. You can run a corrected test as this " \
               "hypothesis's next trial when you choose its next move."

    # -- CONCLUDE: the hypothesis's next move ---------------------------------

    def _one_move(self) -> None:
        if self.move or self.self_fork:
            done = self.move[0] if self.move else f"fork {self.self_fork} to work on it yourself"
            raise ToolError(f"you already chose this hypothesis's next move ({done})")

    def refine_hypothesis(self, reason: str) -> str:
        """Run another trial on this branch: a sharper claim, a fixed check, the next step of the argument."""
        self._require("refine_hypothesis")
        self._one_move()
        reason = " ".join(str(reason).split())
        if not reason:
            raise ToolError("say what the next trial changes and why")
        self.move = ("refine", reason)
        return (f"trial {self.node.trial + 1} comes next: you'll design it after this message, on top of this "
                f"branch's code")

    def fork_hypothesis(self, claim: str, *, type: str = "explanation", delegate: bool = False,
                        reason: str = "") -> str:
        """Branch a sub-hypothesis off this one. It merges back into this branch once it is confirmed."""
        self._require("fork_hypothesis")
        node = self.node
        if not delegate:
            self._one_move()
        reason = " ".join(str(reason).split())
        child, original = self._engine.propose(
            self._rt, parent_id=node.id, kind=NodeKind.HYPOTHESIS, origin="fork", text=claim, hypothesis_type=type,
            relevance=node.relevance, decisiveness=node.decisiveness, est_cost=node.est_cost, lever=node.lever,
            direction_id=node.direction_id)
        if original:
            return f"{child.label} duplicates {original.label} ({original.status}); see the ledger for its result"
        head = self._rt.repo.rev(node.branch)
        # A fork this agent works itself is reserved now, so the run loop never hands it to another agent.
        self._engine.store.update_node(child.id, baseline_commit=head,
                                       **({} if delegate else {"status": Status.ACTIVE}))
        self.forks.append(child.label)
        who = "another agent" if delegate else "you, next"
        self._emit("forked", f"{node.label} forked {child.label}: {child.text}",
                   {"child": child.label, "delegate": delegate, "reason": reason})
        if not delegate:
            self.self_fork = child.label
            return (f"{child.label} forked from this branch at {head[:8]}. You'll work it next ({who}); when it "
                    f"concludes, a confirmed result merges back into {node.label} and you pick {node.label}'s next "
                    f"move again.")
        return (f"{child.label} forked from this branch at {head[:8]}; another agent works it when one is free. "
                f"{node.label} can't conclude until it is done, and a confirmed result merges back into this branch.")

    def conclude_hypothesis(self, reason: str = "", *, novelty: str = "", novelty_note: str = "",
                            sources: list | None = None) -> str:
        """Confirm the current trial's result on fresh data and merge it: into main, or into the parent. Says how
        the claim stands against prior work, from the agent's own search."""
        self._require("conclude_hypothesis")
        self._one_move()
        node = self.node
        if node.verdict != "supported":
            what = f"was {node.verdict}" if node.verdict else "didn't produce a verdict"
            raise ToolError(f"only a supported trial can conclude, and trial {node.trial} {what}. Refine it (another "
                            f"trial) or abandon the hypothesis.")
        if self.flagged:
            raise ToolError("you flagged this trial's check as flawed, so it can't conclude; refine it instead")
        label = None
        if novelty or novelty_note or sources:
            label = novelty_label(novelty, novelty_note, sources)
        elif self._engine.needs_novelty(self._rt, node):
            raise ToolError("say how this claim stands against prior work: search for it (WebSearch, WebFetch), then "
                            "pass novelty (new, extends, known or contradicts), novelty_note and sources")
        if label:
            self._engine.store.update_node(node.id, novelty=json.dumps(label))
        self.move = ("conclude", " ".join(str(reason).split()))
        target = self._engine.merge_target(node)
        return f"{node.label} will be confirmed on fresh data and then merged into {target}"

    def abandon_hypothesis(self, reason: str, *, novelty: str = "", novelty_note: str = "",
                           sources: list | None = None) -> str:
        """Stop working on this hypothesis. Its trials stay in the ledger.

        In DESIGN, before the pre-registration is locked, this sets the hypothesis aside without testing it: the
        usual reason is that prior work already answers it, and then novelty ("known" or "contradicts"),
        novelty_note and sources say which work.
        """
        self._require("abandon_hypothesis")
        self._one_move()
        node = self.node
        reason = " ".join(str(reason).split())
        if not reason:
            raise ToolError("say why you're abandoning it, so later agents learn from it")
        if self.phase == Phase.DESIGN and node.prereg_commit:
            raise ToolError(f"trial {node.trial} is already locked, so it runs; once it has a result you can abandon "
                            f"the hypothesis when you choose its next move")
        if novelty or novelty_note or sources:
            label = novelty_label(novelty, novelty_note, sources)
            self._engine.store.update_node(node.id, novelty=json.dumps(label))
        self.move = ("abandon", reason)
        if self.phase == Phase.DESIGN:
            return f"{node.label} is set aside without a trial; nothing will run"
        return f"{node.label} will be closed"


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
    direction: str = ""  # with a research map: the direction label it belongs to
    check: dict | None = None  # a comparison or computation check instead of an improvement over main
    min_effect: float | None = None
    invalidates: list[str] | None = None  # findings this test would show wrong
    flag: str | None = None  # in ANALYZE: say the check is flawed, with this reason
    moves: list[Move] = field(default_factory=list)  # in CONCLUDE, one per call; none left means no move
    set_aside: str | None = None  # in DESIGN: drop it before locking, with this reason (and its novelty label, if any)
    evidence: str | None = None  # "deterministic" or "statistical" (None: statistical)
    seeds: int | None = None  # statistical: the most runs per arm (None: the contract's discovery seeds)
    resources: dict | None = None  # the machine it asks for (cloud runs only)


@dataclass
class Move:
    """A scripted CONCLUDE: what the hypothesis does next.

    kind is refine (``plan`` is the next trial), fork (``plan`` is the sub-hypothesis; ``delegate`` hands it to
    another agent), conclude, abandon, or wait (no move: the platform applies the verdict, or waits for delegated
    forks and asks again). ``also`` forks more sub-hypotheses for other agents in the same call.
    """
    kind: str
    plan: ScriptedHypothesis | None = None
    delegate: bool = False
    reason: str = ""
    also: list[ScriptedHypothesis] = field(default_factory=list)


@dataclass
class ScriptedQuestion:
    text: str
    hypotheses: list[ScriptedHypothesis]
    relevance: float = 0.8
    decisiveness: float = 0.5
    directions: list[tuple[str, str]] = field(default_factory=list)  # the root question's map: (name, description)


def _by_estimates(a: dict, b: dict) -> str:
    def value(h: dict) -> float:
        e = h["estimates"]
        return scheduler.score(e["relevance"], e["decisiveness"], e["cost"])
    return "a" if value(a) > value(b) else "b" if value(b) > value(a) else "tie"


class ScriptedAgent:
    """Follows a fixed script, looked up by question text or hypothesis claim."""

    def __init__(self, questions: list[ScriptedQuestion], *, ideas: dict[str, list[list[ScriptedHypothesis]]] | None = None,
                 redraws: list[list[tuple[str, str]]] | None = None,
                 novelty: dict[str, tuple[str, str, list[dict]]] | None = None,
                 judge: Callable[[dict, dict], str] | None = None):
        """``judge`` decides a tournament match from the two hypothesis cards: it returns "a", "b" or "tie" (by
        default, the higher estimated relevance x decisiveness / cost wins). ``ideas`` maps a direction label to the batches its successive requests for ideas propose; ``redraws``
        lists the directions each successive map redraw opens; ``novelty`` maps a claim to the (status, note,
        sources) its agent gives when it concludes. A supported trial with a novelty entry and no scripted move
        concludes with that label; with neither, the agent makes no move."""
        self.novelty = {scheduler.normalize_claim(k): v for k, v in (novelty or {}).items()}
        self.questions: dict[str, ScriptedQuestion] = {}
        self.plans: dict[str, ScriptedHypothesis] = {}
        self.seen: list[tuple[str, str, dict]] = []  # (node, phase, what the agent received)
        self.ideas = {k.upper(): list(v) for k, v in (ideas or {}).items()}
        self.redraws = list(redraws or [])
        self.decided: list[tuple[str, dict]] = []  # (node, what CONCLUDE received)
        self.current: dict[str, ScriptedHypothesis] = {}  # node label -> the plan for its current trial
        self.moves_made: dict[str, int] = {}  # node label -> CONCLUDE calls so far
        self.judge = judge or _by_estimates
        for q in questions:
            self._register_question(q)
        for batches in self.ideas.values():
            for batch in batches:
                for h in batch:
                    self._register_plan(h)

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
        for m in h.moves:
            if m.kind == "fork" and m.plan:
                self._register_plan(m.plan)
            for extra in m.also:
                self._register_plan(extra)

    async def work(self, phase: Phase, ctx: Context, tools: AgentTools) -> None:
        if phase == Phase.SURVEY:
            return
        if phase == Phase.JUDGE:
            for m in ctx.matches:
                a, b = m["a"]["label"], m["b"]["label"]
                pick = self.judge(m["a"], m["b"])
                tools.judge_match(a, b, winner={"a": a, "b": b}.get(pick, "tie"),
                                  rationale=f"scripted judgment between {a} and {b}: {pick}")
            return
        if phase == Phase.MAP:
            if ctx.origin == "redraw":
                for name, description in (self.redraws.pop(0) if self.redraws else []):
                    tools.propose_direction(name, description=description)
                return
            q = self.questions.get(scheduler.normalize_claim(ctx.text))
            for name, description in q.directions if q else ():
                tools.propose_direction(name, description=description)
            return
        if phase == Phase.HYPOTHESIZE:
            if ctx.origin == "ideas":
                batches = self.ideas.get((ctx.direction or {}).get("label", ""), [])
                hypotheses = batches.pop(0) if batches else []
            else:
                q = self.questions.get(scheduler.normalize_claim(ctx.text))
                hypotheses = q.hypotheses if q else ()  # a question outside the script (one the user asked) gets none
            for h in hypotheses:
                tools.propose_hypothesis(h.claim, type=h.type, relevance=h.relevance, decisiveness=h.decisiveness,
                                         est_cost=h.est_cost, lever=h.lever, direction=h.direction)
            return

        root = self.plans[scheduler.normalize_claim(ctx.text)]
        plan = self.current.get(ctx.node, root)
        if phase == Phase.CONCLUDE:
            self.decided.append((ctx.node, {"trial": ctx.trial, "trials": ctx.trials, "children": ctx.children,
                                            "problem": ctx.problem, "verdict": ctx.verdict}))
            i = self.moves_made.get(ctx.node, 0)
            self.moves_made[ctx.node] = i + 1
            label = self.novelty.get(scheduler.normalize_claim(plan.claim))
            if i >= len(root.moves):
                if label and (ctx.verdict or {}).get("verdict") == "supported" and not ctx.flagged and not ctx.problem:
                    tools.conclude_hypothesis(novelty=label[0], novelty_note=label[1], sources=label[2])
                return
            move = root.moves[i]
            for extra in move.also:
                tools.fork_hypothesis(extra.claim, type=extra.type, delegate=True)
            if move.kind == "refine":
                tools.refine_hypothesis(move.reason or "next trial")
                self.current[ctx.node] = move.plan
            elif move.kind == "fork":
                tools.fork_hypothesis(move.plan.claim, type=move.plan.type, delegate=move.delegate, reason=move.reason)
            elif move.kind == "conclude":
                kw = dict(novelty=label[0], novelty_note=label[1], sources=label[2]) if label else {}
                tools.conclude_hypothesis(move.reason, **kw)
            elif move.kind == "abandon":
                tools.abandon_hypothesis(move.reason or "abandoned")
            return
        if phase == Phase.DESIGN:
            if plan.set_aside:
                label = self.novelty.get(scheduler.normalize_claim(plan.claim))
                kw = dict(novelty=label[0], novelty_note=label[1], sources=label[2]) if label else {}
                tools.abandon_hypothesis(plan.set_aside, **kw)
                return
            tools.lock_preregistration(claim=plan.claim, type=plan.type, est_cost=plan.est_cost, prediction=plan.prediction,
                                       expected=plan.expected, sweep=plan.sweep, check=plan.check,
                                       min_effect=plan.min_effect, invalidates=plan.invalidates,
                                       evidence=plan.evidence, seeds=plan.seeds, resources=plan.resources)
            if plan.edit is not None:
                plan.edit(tools.worktree_path())
                tools.commit(f"{ctx.node}: {plan.claim}")
        elif phase == Phase.ANALYZE:
            results = tools.get_results()
            self.seen.append((ctx.node, str(phase), results))
            v = results["verdict"]
            tools.write_analysis(f"{v['verdict']}: {v['reason']}")
            if plan.flag:
                tools.flag_check(plan.flag)
            if plan.surprise and (plan.surprise_when is None or v["verdict"] == plan.surprise_when):
                observation, h = plan.surprise
                tools.report_surprise(observation, claim=h.claim, type=h.type, relevance=h.relevance,
                                      decisiveness=h.decisiveness, est_cost=h.est_cost, lever=h.lever,
                                      direction=h.direction)
            if v["verdict"] == plan.followup_when:
                for q in plan.followups:
                    tools.propose_question(q.text, relevance=q.relevance, decisiveness=q.decisiveness)
