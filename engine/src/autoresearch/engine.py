"""The orchestrator.

It staffs queued graph nodes with agents (in scheduler order, within budget),
drives each through its scientific-method phases, runs the frozen code,
computes verdicts, and serializes everything that touches ``main`` through a
merge queue:

* A supported hypothesis is replicated on fresh seeds on top of the current
  ``main``. Improvements that hold up are merged and bump the baseline
  version; explanations are recorded in the ledger and tagged.
* A Doubt retest re-measures an established finding on the current ``main``.
  An improvement that fails is reverted, and every improvement merged after
  it is rechecked.

Budget is one number: each staffed node, extra-seed round, replication and
Doubt retest costs one unit.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import traceback
from dataclasses import dataclass
from pathlib import Path
from statistics import fmean
from typing import Callable

from . import scheduler, verdicts
from .agents import Agent, AgentTools, AgentUnavailable, Context, ToolError
from .contract import Contract
from .db import Store
from .gitrepo import MergeConflict, Repo
from .jobs import MANIFEST, JobBackend, JobSpec, LocalBackend
from .models import Finding, FindingStatus, HypothesisType, Node, NodeKind, Phase, Status, Verdict
from .prereg import PROTECTED_DIR, Preregistration, prereg_path
from .statemachine import INITIAL_PHASE, check_transition
from .toolserver import ToolServer

log = logging.getLogger("autoresearch")


class EngineError(RuntimeError):
    pass


class AgentFailed(Exception):
    """An agent raised during a phase. That's the agent's failure, not the engine's."""


class AgentPaused(Exception):
    """The agent's model is unavailable. Hold new work; retry this node next run."""


WAITING = "waiting: "  # reason prefix for nodes to re-queue on the next run


@dataclass
class Runtime:
    project_id: int
    name: str
    root: Path
    repo: Repo
    contract: Contract

    @property
    def worktrees(self) -> Path:
        return self.root / "worktrees"

    @property
    def scratch(self) -> Path:
        return self.root / "scratch"


class Engine:
    def __init__(self, home: Path | str, *, agents: Callable[[], Agent], backend: JobBackend | None = None,
                 max_parallel: int = 4):
        self.home = Path(home).expanduser().resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.home / "autoresearch.db")
        self.backend = backend or LocalBackend(self.home / "runs")
        self.agents = agents
        self.max_parallel = max_parallel
        self.listeners: list[Callable[[dict], None]] = []
        self.errors: list[str] = []
        self._inflight: dict[tuple, asyncio.Future] = {}
        self._notified: set[str] = set()
        self._paused: str | None = None
        self._hold = False  # the user paused: no new agents or merges until the next run
        self.tool_server = ToolServer()  # started on demand by agents that run as separate processes

    # ------------------------------------------------------------------ events

    def emit(self, pid: int, node_id: int | None, kind: str, message: str, data: dict | None = None) -> None:
        event = self.store.insert_event(pid, node_id, kind, message, data)
        log.info("[%s] %s", kind, message)
        for listener in self.listeners:
            listener(event)

    def _notify_once(self, rt: Runtime, key: str, message: str) -> None:
        if key not in self._notified:
            self._notified.add(key)
            self.emit(rt.project_id, None, "budget", message)

    # ---------------------------------------------------------------- projects

    def create_project(self, name: str, *, baseline: Path | str, contract: Contract, question: str, budget: int) -> int:
        baseline = Path(baseline)
        if not (baseline / MANIFEST).exists():
            raise EngineError(f"{baseline} has no {MANIFEST}")
        if self.store.project_by_name(name):
            raise EngineError(f"a project named {name!r} already exists")
        root = self.home / "projects" / name
        repo = Repo.create(root / "repo", baseline)
        pid = self.store.create_project(name, str(repo.path), contract.to_json(), budget)
        self.store.add_version(pid, 0, repo.rev("main"), None, "baseline")
        rt = self.runtime(pid)
        self.emit(pid, None, "project", f"Project {name} created. Budget: {budget} agents.")
        self.propose(rt, parent_id=None, kind=NodeKind.QUESTION, origin="root", text=question,
                     relevance=1.0, decisiveness=1.0, est_cost=0.0)
        return pid

    def runtime(self, pid: int) -> Runtime:
        row = self.store.project(pid)
        repo = Repo(row["repo_path"])
        return Runtime(pid, row["name"], repo.path.parent, repo, Contract.from_json(row["contract"]))

    def set_budget(self, pid: int, budget: int) -> None:
        self.store.set_budget(pid, budget)
        self._notified.clear()

    def set_rank(self, pid: int, label: str, rank: int | None) -> None:
        """Manual reordering (dragging a node in the queue). Lower runs sooner."""
        node = self.store.node_by_label(pid, label)
        self.store.update_node(node.id, rank_override=rank)

    def propose(self, rt: Runtime, *, parent_id: int | None, kind: NodeKind, origin: str, text: str,
                hypothesis_type: str | None = None, relevance: float = 0.5, decisiveness: float = 0.5,
                est_cost: float = 1.0, dedup: bool = True) -> tuple[Node, Node | None]:
        """Add a node to the graph. Returns (node, original) where original is set for duplicates."""
        text = " ".join(str(text).split())
        if not text:
            raise ToolError("text is required")
        if kind == NodeKind.HYPOTHESIS:
            try:
                hypothesis_type = str(HypothesisType(hypothesis_type or HypothesisType.IMPROVEMENT))
            except ValueError:
                raise ToolError("type must be 'improvement' or 'explanation'") from None
        relevance = min(max(float(relevance), 0.0), 1.0)
        decisiveness = min(max(float(decisiveness), 0.0), 1.0)
        est_cost = max(float(est_cost), 0.0)
        normalized = scheduler.normalize_claim(text)
        original = self.store.find_original(rt.project_id, kind, normalized) if dedup else None
        node = self.store.insert_node(
            project_id=rt.project_id, kind=str(kind), parent_id=parent_id, origin=origin, text=text,
            hypothesis_type=hypothesis_type, normalized=normalized, phase=str(INITIAL_PHASE[kind]),
            status=str(Status.DUPLICATE if original else Status.QUEUED),
            relevance=relevance, decisiveness=decisiveness, est_cost=est_cost,
            score=scheduler.score(relevance, decisiveness, est_cost),
            duplicate_of=original.id if original else None,
            reason=f"same claim as {original.label}" if original else None,
        )
        if original:
            self.emit(rt.project_id, node.id, "duplicate", f"{node.label} duplicates {original.label}; not run")
        else:
            self.emit(rt.project_id, node.id, "proposed", f"{node.label} [{origin}] {text}", {"score": node.score})
        return node, original

    def hold(self, pid: int) -> None:
        """Pause a running project: staff no new agents and start no merges. Work in progress finishes."""
        if not self._hold:
            self._hold = True
            self.emit(pid, None, "held", "Paused: no new agents will start; work in progress will finish.")

    def ask(self, pid: int, question: str, parent_label: str | None = None) -> str:
        """The user adds a question anywhere in the graph. It is staffed like any other node."""
        rt = self.runtime(pid)
        parent = self.store.node_by_label(pid, parent_label) if parent_label else None
        node, original = self.propose(rt, parent_id=parent.id if parent else None, kind=NodeKind.QUESTION,
                                      origin="user", text=question, relevance=1.0, decisiveness=1.0, est_cost=0.0)
        return (original or node).label

    def doubt(self, pid: int, finding_label: str, reason: str = "Doubt") -> None:
        """Queue a retest of an established finding on the current main. Call ``run`` to process it."""
        f = self.store.finding_by_label(pid, finding_label)
        if f.status != FindingStatus.ESTABLISHED:
            raise EngineError(f"{f.label} is {f.status}")
        self.store.enqueue_merge(pid, "doubt", node_id=f.node_id, finding_id=f.id, reason=reason)
        self.emit(pid, f.node_id, "doubt_queued", f"{f.label} queued for a Doubt retest")

    def is_stale(self, pid: int, finding: Finding) -> bool:
        contract = self.runtime(pid).contract
        current = self.store.current_version(pid)
        return finding.status == FindingStatus.ESTABLISHED and current - finding.measured_on_version >= contract.stale_after

    def ledger(self, rt: Runtime) -> list[dict]:
        """What agents may know about prior work. Validation numbers only."""
        entries: list[dict] = []
        for n in self.store.nodes(rt.project_id, kind=NodeKind.HYPOTHESIS):
            if n.status == Status.DUPLICATE:
                continue
            entry = {"label": n.label, "claim": n.text, "type": n.hypothesis_type, "status": n.status}
            if n.discovery:
                d = json.loads(n.discovery)
                entry.update(verdict=d["verdict"], metric=d["primary"]["metric"], effect=d["primary"]["effect"])
            if n.reason:
                entry["reason"] = n.reason
            entries.append(entry)
        for f in self.store.findings(rt.project_id):
            entries.append({"label": f.label, "finding": f.claim, "status": f.status, "metric": f.metric,
                            "effect": f.effect, "ci": [f.ci_low, f.ci_high], "measured_on": f"v{f.measured_on_version}"})
        for c in self.store.claims(rt.project_id):
            entries.append({"source": "external", "claim": c["claim"], "setting": c["setting"],
                            "effect": c["effect"], "citation": c["citation"]})
        return entries

    # ---------------------------------------------------------------- run loop

    async def run(self, pid: int) -> None:
        """Work the project until nothing more can happen: idle, or out of budget."""
        try:
            await self._run(pid)
        finally:
            await self.tool_server.stop()

    async def _run(self, pid: int) -> None:
        rt = self.runtime(pid)
        self._inflight = {}
        self._notified.clear()
        self._paused = None
        self._hold = False
        self._recover(rt)
        await self._evaluate_pending_versions(rt)

        running: dict[asyncio.Task, tuple[str, int]] = {}
        merging = False
        while True:
            if not merging and not self._hold:
                item = self.store.next_merge_item(pid)
                if item is not None:
                    self.store.set_merge_status(item["id"], "running")
                    if self.store.try_spend(pid, 1):
                        running[asyncio.create_task(self._merge_item(rt, item))] = ("merge", item["id"])
                        merging = True
                    else:
                        self.store.set_merge_status(item["id"], "pending")
                        self._notify_once(rt, "merge", "Budget spent: the merge queue is waiting. Raise the budget to replicate pending results.")

            active = sum(1 for kind, _ in running.values() if kind == "node")
            while active < self.max_parallel and self._paused is None and not self._hold:
                queued = [n for n in scheduler.order(self.store.nodes(pid, status=Status.QUEUED)) if self._ready(n)]
                if not queued:
                    break
                if not self.store.try_spend(pid, 1, reserve=self.store.pending_merges(pid)):
                    self._notify_once(rt, "staff", "Budget spent: no new agents will be staffed.")
                    break
                node = queued[0]
                self.store.update_node(node.id, status=Status.ACTIVE)
                self.emit(pid, node.id, "staffed", f"{node.label} staffed (score {node.score:.3g}): {node.text}")
                running[asyncio.create_task(self._work_node(rt, node.id))] = ("node", node.id)
                active += 1

            if not running:
                break
            done, _ = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                kind, ident = running.pop(task)
                if kind == "merge":
                    merging = False
                exc = task.exception()
                if exc is not None:
                    self._crashed(rt, kind, ident, exc)
                elif kind == "merge":
                    self.store.set_merge_status(ident, "done")

        project = self.store.project(pid)
        n_findings = sum(f.status == FindingStatus.ESTABLISHED for f in self.store.findings(pid))
        summary = (f"{n_findings} established findings; main is v{self.store.current_version(pid)}; "
                   f"budget used {project['spent']}/{project['budget']}.")
        waiting = self.store.pending_merges(pid)
        queued = len(self.store.nodes(pid, status=Status.QUEUED))
        if project["spent"] >= project["budget"] and (waiting or queued):
            parts = [f"{waiting} supported result{'s' if waiting != 1 else ''} waiting to replicate"] if waiting else []
            parts += [f"{queued} idea{'s' if queued != 1 else ''} queued"] if queued else []
            self.emit(pid, None, "budget", f"Out of budget: {' and '.join(parts)}. Raise the budget to continue. {summary}")
        else:
            self.emit(pid, None, "idle", f"Idle. {summary}")

    def _ready(self, node: Node) -> bool:
        """A node waits while any ancestor hypothesis is undecided, so it builds on the result."""
        parent_id = node.parent_id
        while parent_id is not None:
            parent = self.store.node(parent_id)
            if parent.kind == NodeKind.HYPOTHESIS and parent.status in (Status.ACTIVE, Status.AWAITING_MERGE):
                return False
            parent_id = parent.parent_id
        return True

    def _recover(self, rt: Runtime) -> None:
        """Clean up after an interrupted run, and re-queue nodes that were waiting on an agent."""
        for node in self.store.nodes(rt.project_id, status=Status.ACTIVE):
            self.store.update_node(node.id, status=Status.PARKED, reason=f"{WAITING}interrupted before finishing")
        for node in self.store.nodes(rt.project_id, status=Status.PARKED):
            if node.reason and node.reason.startswith(WAITING):
                self._requeue(rt, node)

    def _requeue(self, rt: Runtime, node: Node) -> None:
        """Start a node over from its first phase. Its children, if any, stay."""
        rt.repo.remove_worktree(rt.worktrees / node.label)
        if node.branch:
            rt.repo.delete_branch(node.branch)
        self.store.delete_prereg(node.id)
        self.store.update_node(
            node.id, phase=str(INITIAL_PHASE[NodeKind(node.kind)]), status=Status.QUEUED, reason=None,
            branch=None, baseline_commit=None, prereg_commit=None, treatment_commit=None, seeds_used=0,
            verdict=None, discovery=None, analysis=None, agent_session=None,
        )
        self.store.refund(rt.project_id, 1)  # it is charged again when staffed
        self.emit(rt.project_id, node.id, "requeued", f"{node.label} re-queued ({node.reason.removeprefix(WAITING)})")
        self.store.conn.execute(
            "UPDATE merge_queue SET status = 'pending' WHERE project_id = ? AND status = 'running'", (rt.project_id,)
        )

    def _crashed(self, rt: Runtime, kind: str, ident: int, exc: BaseException) -> None:
        tb = "".join(traceback.format_exception(exc))
        self.errors.append(tb)
        log.error("engine error in %s %s:\n%s", kind, ident, tb)
        if kind == "node":
            node = self.store.node(ident)
            self.store.update_node(ident, status=Status.PARKED, reason=f"engine error: {exc}")
            self.emit(rt.project_id, ident, "error", f"{node.label} stopped by an engine error: {exc}", {"traceback": tb})
        else:
            self.store.set_merge_status(ident, "error")
            self.emit(rt.project_id, None, "error", f"merge queue item {ident} failed: {exc}", {"traceback": tb})

    # ------------------------------------------------------------ node work

    async def _work_node(self, rt: Runtime, node_id: int) -> None:
        try:
            if self.store.node(node_id).kind == NodeKind.QUESTION:
                await self._work_question(rt, node_id)
            else:
                await self._work_hypothesis(rt, node_id)
        except AgentFailed as e:
            node = self.store.node(node_id)
            if node.status == Status.ACTIVE:  # after a verdict, the platform's status stands
                self.store.update_node(node_id, status=Status.PARKED, reason=str(e))
            self.emit(rt.project_id, node_id, "agent_failed", f"{node.label}: {e}")
        except AgentPaused as e:
            node = self.store.node(node_id)
            if node.status == Status.ACTIVE:
                self.store.update_node(node_id, status=Status.PARKED, reason=f"{WAITING}{e}")
            if self._paused is None:
                self._paused = str(e)
                self.emit(rt.project_id, node_id, "paused",
                          f"Agents are unavailable, so new work is on hold: {e}. Run again once it's fixed; "
                          f"waiting nodes are re-queued then.")

    async def _agent(self, agent: Agent, phase: Phase, ctx: Context, tools: AgentTools) -> None:
        try:
            await agent.work(phase, ctx, tools)
        except AgentUnavailable as e:
            raise AgentPaused(str(e)) from e
        except Exception as e:
            raise AgentFailed(f"agent failed during {phase}: {e!r}") from e

    def _phase(self, rt: Runtime, node_id: int, to: Phase, **fields) -> None:
        node = self.store.node(node_id)
        check_transition(node.kind, node.phase, to)
        self.store.update_node(node_id, phase=str(to), **fields)
        self.emit(rt.project_id, node_id, "phase", f"{node.label}: {node.phase} -> {to}",
                  {"from": str(node.phase), "to": str(to)})

    def _context(self, rt: Runtime, node: Node, **extra) -> Context:
        prereg = self.store.prereg(node.id)
        return Context(
            project=rt.name, node=node.label, kind=node.kind, text=node.text, hypothesis_type=node.hypothesis_type,
            baseline_version=self.store.current_version(rt.project_id), contract=rt.contract,
            ledger=self.ledger(rt), preregistration=json.loads(prereg["body"]) if prereg else None, **extra,
        )

    def _prereg(self, node_id: int) -> Preregistration:
        row = self.store.prereg(node_id)
        if row is None:
            raise EngineError(f"node {node_id} has no pre-registration")
        return Preregistration.from_json(row["body"])

    async def _work_question(self, rt: Runtime, node_id: int) -> None:
        agent = self.agents()
        node = self.store.node(node_id)
        wt = rt.worktrees / node.label  # a read-only look at the current main
        rt.repo.add_worktree(wt, rt.repo.rev("main"), detach=True)
        try:
            ctx = dict(worktree=wt, agent_dir=self._agent_dir(rt, node))
            await self._agent(agent, Phase.SURVEY, self._context(rt, node, **ctx), AgentTools(self, rt, node_id, Phase.SURVEY))
            self._phase(rt, node_id, Phase.HYPOTHESIZE)
            await self._agent(agent, Phase.HYPOTHESIZE, self._context(rt, node, **ctx),
                              AgentTools(self, rt, node_id, Phase.HYPOTHESIZE))
        finally:
            rt.repo.remove_worktree(wt)
        children = [n for n in self.store.nodes(rt.project_id) if n.parent_id == node_id]
        self._phase(rt, node_id, Phase.DONE, status=Status.DONE, reason=f"proposed {len(children)} hypotheses")

    def _agent_dir(self, rt: Runtime, node: Node) -> Path:
        path = rt.root / "agents" / node.label
        path.mkdir(parents=True, exist_ok=True)
        return path

    async def smoke_test(self, rt: Runtime, tree: Path) -> tuple[bool, str]:
        smoke = getattr(self.backend, "smoke", None)
        if smoke is None:
            return True, "this backend has no smoke test"
        return await smoke(tree)

    async def _work_hypothesis(self, rt: Runtime, node_id: int) -> None:
        pid = rt.project_id
        node = self.store.node(node_id)
        agent = self.agents()
        base = rt.repo.rev("main")
        version = self.store.current_version(pid)
        branch = f"h/{node.label}"
        rt.repo.create_branch(branch, base)
        wt = rt.worktrees / node.label
        rt.repo.add_worktree(wt, branch)
        self.store.update_node(node_id, branch=branch, baseline_commit=base)
        try:
            # DESIGN: the agent locks a pre-registration, then changes code.
            adir = self._agent_dir(rt, node)
            await self._agent(agent, Phase.DESIGN, self._context(rt, node, worktree=wt, agent_dir=adir),
                              AgentTools(self, rt, node_id, Phase.DESIGN))
            problem = self._check_frozen(rt, node_id, wt)
            if problem:
                self._phase(rt, node_id, Phase.DONE, status=Status.CLOSED, reason=problem)
                self.emit(pid, node_id, "closed", f"{node.label} closed: {problem}")
                return

            # RUN: the platform runs the frozen commit against the baseline it branched from.
            treatment = rt.repo.rev(branch)
            self._phase(rt, node_id, Phase.RUN, treatment_commit=treatment)
            prereg = self._prereg(node_id)
            self.emit(pid, node_id, "running", f"{node.label}: {prereg.seeds} seeds, {treatment[:8]} vs v{version} ({base[:8]})")
            result, problem, seeds = await self._decide(rt, node, treatment, base, prereg, fresh=False)
            if result is None:
                self._phase(rt, node_id, Phase.DONE, status=Status.CLOSED, reason=problem, seeds_used=len(seeds))
                self.emit(pid, node_id, "closed", f"{node.label} closed: {problem}")
                return
            self.store.update_node(node_id, verdict=str(result.verdict), discovery=json.dumps(result.to_dict()),
                                   seeds_used=len(seeds))
            self.emit(pid, node_id, "verdict", f"{node.label} {result.verdict}: {result.reason}", result.to_dict())

            # ANALYZE: the agent reads validation results; surprises become new hypotheses.
            self._phase(rt, node_id, Phase.ANALYZE)
            node = self.store.node(node_id)
            await self._agent(agent, Phase.ANALYZE, self._context(rt, node, worktree=wt, agent_dir=adir, verdict=result.to_dict()),
                              AgentTools(self, rt, node_id, Phase.ANALYZE))

            # CONCLUDE: the platform applies the verdict; the agent may open follow-up questions.
            if result.verdict == Verdict.SUPPORTED:
                status, reason = Status.AWAITING_MERGE, "supported; waiting to replicate on the current main"
            elif result.verdict == Verdict.REFUTED:
                status, reason = Status.CLOSED, f"refuted: {result.reason}"
            else:
                status, reason = Status.PARKED, f"inconclusive after {len(seeds)} seeds: {result.reason}"
            self._phase(rt, node_id, Phase.CONCLUDE, status=status, reason=reason)
            if status == Status.AWAITING_MERGE:
                self.store.enqueue_merge(pid, "replicate", node_id=node_id, reason=reason)
            node = self.store.node(node_id)
            await self._agent(agent, Phase.CONCLUDE, self._context(rt, node, worktree=wt, agent_dir=adir, verdict=result.to_dict()),
                              AgentTools(self, rt, node_id, Phase.CONCLUDE))
            self._phase(rt, node_id, Phase.DONE)
        finally:
            rt.repo.remove_worktree(wt)

    def _check_frozen(self, rt: Runtime, node_id: int, wt: Path) -> str | None:
        """Why this branch can't run, or None. Only committed code runs."""
        node = self.store.node(node_id)
        if node.prereg_commit is None:
            return "design ended without a locked pre-registration"
        head = rt.repo.rev(node.branch)
        commits = rt.repo.commits_between(node.baseline_commit, head)
        if not commits or commits[0] != node.prereg_commit:
            return "the pre-registration is not the first commit on the branch"
        if head == node.prereg_commit:
            return "no change was committed after the pre-registration"
        if rt.repo.changed_paths(node.prereg_commit, head, PROTECTED_DIR):
            return f"commits after the pre-registration modified {PROTECTED_DIR}"
        body = rt.repo.show_file(node.prereg_commit, prereg_path(node.label))
        if hashlib.sha256(body.encode()).hexdigest() != self.store.prereg(node_id)["sha256"]:
            return "the committed pre-registration does not match the locked hash"
        if rt.repo.is_dirty(wt):
            self.emit(rt.project_id, node_id, "note", f"{node.label}: uncommitted changes were discarded")
        return None

    # --------------------------------------------------- measuring and deciding

    async def _measure(self, rt: Runtime, commit: str, seeds: list[int], splits: tuple[str, ...]) -> None:
        """Make sure every (commit, seed, split) has a recorded run. Runs are cached forever."""
        loop = asyncio.get_running_loop()
        mine, theirs = [], []
        for s in seeds:
            if self.store.has_run(commit, s, splits):
                continue
            key = (commit, s, splits)
            if key in self._inflight:
                theirs.append(self._inflight[key])
            else:
                self._inflight[key] = loop.create_future()
                mine.append(s)
        if mine:
            try:
                for o in await self.backend.run(rt.repo, JobSpec(commit, tuple(mine), splits)):
                    self.store.record_run(commit, o.seed, splits, o.ok, o.metrics, o.error, o.log_path)
            finally:
                for s in mine:
                    fut = self._inflight.pop((commit, s, splits))
                    if not fut.done():
                        fut.set_result(None)
        if theirs:
            await asyncio.gather(*theirs)

    async def _compare(self, rt: Runtime, treatment: str, baseline: str, seeds: list[int],
                       prereg: Preregistration) -> tuple[verdicts.VerdictResult | None, str | None]:
        await asyncio.gather(self._measure(rt, treatment, seeds, ("val",)), self._measure(rt, baseline, seeds, ("val",)))
        base_vals, base_failed = self.store.values(baseline, seeds, "val")
        if base_failed:
            seed, err = next(iter(base_failed.items()))
            raise EngineError(f"baseline {baseline[:8]} failed on {len(base_failed)} seeds (seed {seed}: {err})")
        vals, failed = self.store.values(treatment, seeds, "val")
        if failed:
            seed, err = next(iter(failed.items()))
            return None, f"the changed code failed on {len(failed)} of {len(seeds)} seeds (seed {seed}: {err})"
        try:
            return verdicts.evaluate(rt.contract, prereg.metric, prereg.min_effect, vals, base_vals), None
        except KeyError as e:
            return None, str(e.args[0])

    def _seeds(self, rt: Runtime, start: int, k: int, fresh: bool) -> list[int]:
        return self.store.allocate_fresh_seeds(rt.project_id, k) if fresh else list(range(start, start + k))

    async def _decide(self, rt: Runtime, node: Node, treatment: str, baseline: str, prereg: Preregistration,
                      *, fresh: bool) -> tuple[verdicts.VerdictResult | None, str | None, list[int]]:
        """Compare, adding seed rounds while inconclusive and budget allows.

        Discovery uses seeds 0, 1, 2, ...; replications and Doubt retests use
        fresh seeds never used before in the project.
        """
        c, pid = rt.contract, rt.project_id
        seeds = self._seeds(rt, 0, max(prereg.seeds, c.replication_seeds) if fresh else prereg.seeds, fresh)
        result, problem = await self._compare(rt, treatment, baseline, seeds, prereg)
        while result is not None and result.verdict == Verdict.INCONCLUSIVE and len(seeds) < c.max_seeds:
            # Discovery rounds leave room for pending replications; merge-queue work doesn't need to.
            reserve = 0 if fresh else self.store.pending_merges(pid)
            if not self.store.try_spend(pid, 1, reserve=reserve):
                self.emit(pid, node.id, "budget", f"{node.label}: still inconclusive; no budget for more seeds")
                break
            k = min(c.seed_step, c.max_seeds - len(seeds))
            self.emit(pid, node.id, "more_seeds", f"{node.label} inconclusive ({result.reason}); adding {k} seeds")
            seeds += self._seeds(rt, len(seeds), k, fresh)
            result, problem = await self._compare(rt, treatment, baseline, seeds, prereg)
        return result, problem, seeds

    # -------------------------------------------------------------- merge queue

    async def _merge_item(self, rt: Runtime, item) -> None:
        if item["kind"] == "replicate":
            await self._replicate(rt, self.store.node(item["node_id"]))
        elif item["kind"] == "doubt":
            await self._doubt(rt, self.store.finding(item["finding_id"]), item["reason"] or "Doubt")
        else:
            raise EngineError(f"unknown merge queue item {item['kind']!r}")

    async def _replicate(self, rt: Runtime, node: Node) -> None:
        pid = rt.project_id
        prereg = self._prereg(node.id)
        version = self.store.current_version(pid)
        main = rt.repo.rev("main")
        try:
            candidate = rt.repo.merge_scratch(
                main, node.branch, message=f"Merge {node.label}: {prereg.claim}",
                scratch=rt.scratch / f"merge-{node.label}", keep_ref=f"refs/autoresearch/candidates/{node.label}",
            )
        except MergeConflict:
            # The change no longer applies to main. Test it again from scratch on the current main.
            retry, _ = self.propose(rt, parent_id=node.id, kind=NodeKind.HYPOTHESIS, origin="rebase", text=node.text,
                                    hypothesis_type=node.hypothesis_type, relevance=node.relevance,
                                    decisiveness=node.decisiveness, est_cost=node.est_cost, dedup=False)
            reason = f"conflicts with main at v{version}; re-queued on the current main as {retry.label}"
            self.store.update_node(node.id, status=Status.CLOSED, reason=reason)
            self.emit(pid, node.id, "conflict", f"{node.label} {reason}")
            return

        self.emit(pid, node.id, "replicating", f"{node.label}: replicating on v{version} with fresh seeds")
        result, problem, seeds = await self._decide(rt, node, candidate, main, prereg, fresh=True)
        if result is None:
            self.store.update_node(node.id, status=Status.CLOSED, reason=f"replication runs failed: {problem}")
            self.emit(pid, node.id, "closed", f"{node.label} closed: replication runs failed: {problem}")
            return
        self.store.update_node(node.id, replication=json.dumps(result.to_dict()))
        if result.verdict != Verdict.SUPPORTED:
            reason = f"failed replication on v{version} ({result.verdict}: {result.reason})"
            self.store.update_node(node.id, status=Status.CLOSED, reason=reason)
            self.emit(pid, node.id, "replication_failed", f"{node.label} {reason}", result.to_dict())
            return

        discovery = json.loads(node.discovery)
        provenance = {
            "hypothesis": node.label, "branch": node.branch, "preregistration_sha256": self.store.prereg(node.id)["sha256"],
            "prereg_commit": node.prereg_commit, "treatment_commit": node.treatment_commit,
            "discovery_baseline_commit": node.baseline_commit, "discovery": discovery, "discovery_seeds": node.seeds_used,
            "replication_main_commit": main, "candidate_commit": candidate, "replication": result.to_dict(),
            "replication_seeds": seeds,
        }
        cmp = result.primary
        common = dict(project_id=pid, node_id=node.id, type=prereg.type, claim=prereg.claim, metric=prereg.metric,
                      effect=cmp.effect, ci_low=cmp.ci_low, ci_high=cmp.ci_high, p_value=cmp.p_value,
                      n_seeds=cmp.n_treatment, measured_on_version=version, status=str(FindingStatus.ESTABLISHED),
                      provenance=json.dumps(provenance))
        if prereg.type == HypothesisType.IMPROVEMENT:
            rt.repo.fast_forward_main(candidate)
            new_version = version + 1
            rt.repo.tag(f"baseline/v{new_version}", candidate)
            finding = self.store.insert_finding(merge_commit=candidate, **common)
            self.store.add_version(pid, new_version, candidate, finding.id, f"{finding.label}: {prereg.claim}")
            reason = f"replicated on v{version}; merged as {finding.label}; main is now v{new_version}"
            self.store.update_node(node.id, status=Status.MERGED, reason=reason)
            self.emit(pid, node.id, "merged", f"{node.label} {reason}", {"finding": finding.label})
            await self._evaluate_version(rt, new_version)
        else:
            finding = self.store.insert_finding(merge_commit=None, **common)
            rt.repo.tag(f"finding/{finding.label}", node.treatment_commit)
            reason = f"replicated on v{version}; recorded as {finding.label}"
            self.store.update_node(node.id, status=Status.MERGED, reason=reason)
            self.emit(pid, node.id, "established", f"{node.label} {reason}", {"finding": finding.label})

    async def _doubt(self, rt: Runtime, finding: Finding, reason: str) -> None:
        pid = rt.project_id
        if finding.status != FindingStatus.ESTABLISHED:
            self.emit(pid, finding.node_id, "doubt_skipped", f"{finding.label} is already {finding.status}")
            return
        node = self.store.node(finding.node_id)
        prereg = self._prereg(node.id)
        version = self.store.current_version(pid)
        main = rt.repo.rev("main")
        n = len(self.store.doubts(finding.id)) + 1
        scratch, ref = rt.scratch / f"doubt-{finding.label}-{n}", f"refs/autoresearch/doubts/{finding.label}-{n}"
        try:
            if finding.type == HypothesisType.IMPROVEMENT:
                # Current main, with and without this finding's merge.
                baseline = rt.repo.revert_scratch(main, finding.merge_commit, message=f"Without {finding.label} (Doubt {n})",
                                                  scratch=scratch, keep_ref=ref)
                treatment = main
            else:
                treatment = rt.repo.merge_scratch(main, node.branch, message=f"Doubt {n}: {finding.label} on v{version}",
                                                  scratch=scratch, keep_ref=ref)
                baseline = main
        except MergeConflict as e:
            self.store.record_doubt(finding.id, reason, "unresolved", {"error": str(e), "version": version})
            self.emit(pid, node.id, "doubt_unresolved", f"{finding.label}: can't isolate it on v{version} ({e})")
            return

        self.emit(pid, node.id, "doubting", f"{finding.label}: retesting on v{version} with fresh seeds ({reason})")
        result, problem, seeds = await self._decide(rt, node, treatment, baseline, prereg, fresh=True)
        verdict = str(result.verdict) if result else "failed"
        self.store.record_doubt(finding.id, reason, verdict, {
            "version": version, "seeds": seeds, "result": result.to_dict() if result else None, "problem": problem,
        })
        if result is not None and result.verdict == Verdict.SUPPORTED:
            cmp = result.primary  # the card shows the latest measurement; history stays in doubts
            self.store.update_finding(finding.id, measured_on_version=version, effect=cmp.effect, ci_low=cmp.ci_low,
                                      ci_high=cmp.ci_high, p_value=cmp.p_value, n_seeds=cmp.n_treatment)
            self.emit(pid, node.id, "doubt_passed", f"{finding.label} held up on v{version}: {result.reason}")
            return

        why = result.reason if result else problem
        self.store.update_finding(finding.id, status=str(FindingStatus.REVERTED))
        self.store.update_node(node.id, status=Status.REVERTED, reason=f"failed Doubt on v{version}: {why}")
        self.emit(pid, node.id, "doubt_failed", f"{finding.label} failed its Doubt retest on v{version}: {why}")
        if finding.type != HypothesisType.IMPROVEMENT:
            return
        try:
            revert = rt.repo.revert_on_main(finding.merge_commit, f"Revert {finding.label} after a failed Doubt retest")
        except MergeConflict as e:
            self.emit(pid, node.id, "error", f"{finding.label} failed Doubt but its code can't be reverted cleanly: {e}")
            return
        new_version = version + 1
        rt.repo.tag(f"baseline/v{new_version}", revert)
        self.store.add_version(pid, new_version, revert, None, f"revert {finding.label}")
        self.emit(pid, node.id, "reverted", f"main reverted {finding.label}; main is now v{new_version}")
        await self._evaluate_version(rt, new_version)
        for later in self.store.findings(pid):
            if later.id > finding.id and later.type == HypothesisType.IMPROVEMENT and later.status == FindingStatus.ESTABLISHED:
                self.store.enqueue_merge(pid, "doubt", node_id=later.node_id, finding_id=later.id,
                                         reason=f"recheck after reverting {finding.label}")

    # ------------------------------------------------------- baseline versions

    async def _evaluate_version(self, rt: Runtime, version: int) -> None:
        """Score a baseline version on validation and test. The only place test is ever run."""
        row = self.store.version(rt.project_id, version)
        seeds = list(range(rt.contract.discovery_seeds))
        await self._measure(rt, row["commit_sha"], seeds, ("val", "test"))
        means = {}
        for split in ("val", "test"):
            vals, failed = self.store.values(row["commit_sha"], seeds, split)
            if failed:
                raise EngineError(f"baseline v{version} failed to run on {split}: {next(iter(failed.values()))}")
            means[split] = {m: fmean(v) for m, v in vals.items()}
        self.store.set_version_metrics(rt.project_id, version, means["val"], means["test"])
        primary = rt.contract.primary.name
        self.emit(rt.project_id, None, "version",
                  f"v{version}: {primary} val {means['val'][primary]:.4f}, test {means['test'][primary]:.4f}",
                  {"version": version, **means})

    async def _evaluate_pending_versions(self, rt: Runtime) -> None:
        for row in self.store.versions(rt.project_id):
            if row["val"] is None:
                await self._evaluate_version(rt, row["version"])
