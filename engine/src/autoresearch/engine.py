"""The orchestrator.

It staffs queued graph nodes with agents (in scheduler order, up to the budget),
drives each through its scientific-method phases, runs the frozen code,
computes verdicts, and serializes everything that touches ``main`` through a
merge queue:

* A supported hypothesis is replicated on fresh seeds on top of the current
  ``main``. Improvements that hold up are merged and bump the baseline
  version; explanations are recorded in the ledger and tagged.
* A Doubt retest re-measures an established finding on the current ``main``.
  An improvement that fails is reverted, and every improvement merged after
  it is rechecked.

A hypothesis is a branch, and the agent staffing it is a worker. The agent runs
one pre-registered trial at a time and then picks the hypothesis's next move:
refine it (another trial on the same branch), fork a sub-hypothesis (worked by
itself next, in the same session, or by another agent), conclude it, or
abandon it. A sub-hypothesis branches from its parent's code and, once
confirmed on fresh data, merges back into its parent, never into ``main``. A
hypothesis can't conclude while a sub-hypothesis is open.

Budget is one number: how many agents may work at once. A staffed node holds
its agent from its first phase to its last (an agent waiting for another
agent's sub-hypothesis doesn't count); then that agent is free and takes the
next node in the queue. Replications, extra seed rounds and Doubt retests
run experiments, not agents, so they don't count. A project runs until its
queue is empty, it is paused, or it looks saturated.

Agent tokens go only to decisions that need judgment:

* Ideas are generated on demand. A question (which proposes ideas) is staffed
  only when few untested ideas are waiting, so ideas don't pile up and go stale.
* Each hypothesis names its lever (the setting or component it changes). A
  lever may have only a few ideas waiting, and its ideas rank lower each time
  one is tested without a win.
* A sweep tests many settings of one lever as a single hypothesis.
* An agent analyzes a result only when it falls outside the pre-registered
  prediction; expected results are written up by the platform.
* After a run of tests with no win, no new agents start until the user asks
  a question or presses Run again.

The research map decides where agents look. The root question's agent first
draws directions (broad lines of attack), and every hypothesis names one. The
scheduler gives the next agent to the direction whose payoff draw is highest
(see ``scheduler``): a test earns 1 for a finding and 0.5 for a confirmed
surprise. A surprise counts only if it shows up again on fresh seeds, since
broken code and noise produce surprises too. The map is redrawn after every
finding, and once more when every direction has gone quiet; if they are all
quiet after that, the project stops. Projects without directions keep the
older rule: stop after a run of tests with no win.
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import random
import shutil
import traceback
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import fmean
from typing import Callable, Sequence

from . import scheduler, tournament, verdicts
from .agents import NOVELTY_SAID, Agent, AgentTools, AgentUnavailable, Context, ToolError
from .contract import Contract
from .db import Store, now
from .gitrepo import GitError, MergeConflict, Repo
from .lean import LeanChecker, LeanUnavailable
from .literature import SemanticScholar
from .jobs import MANIFEST, RUN_POINTER, ComputeUnavailable, JobBackend, JobSpec, LocalBackend
from .models import (Direction, DirectionStatus, Finding, FindingStatus, HypothesisType, Node, NodeKind, Phase,
                     Status, Verdict)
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
# Agents that failed in a row, with no agent succeeding in between, before the run pauses. One failure is the work's;
# a string of them is far more likely the provider (a limit or outage whose message nobody recognised), and failing
# each node would set aside real ideas and ask for more, round after round.
FAILURES_TO_PAUSE = 3
RETIRED = "retired: "  # reason prefix for ideas a map redraw set aside (parked, still visible)
DROPPED = "dropped by you"  # reason for queued ideas the user dropped (parked, still visible)
SET_ASIDE = "set aside before testing: "  # reason prefix for hypotheses dropped in DESIGN (usually: already known)
MAX_QUEUED_PER_LEVER = 2  # untested ideas one lever may have waiting
EVOLVE_PER_ROUND = 2  # improved hypotheses one tournament round may add
SATURATED_AFTER = 12  # tests in a row with no win before no new agents start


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

    @property
    def heldout(self) -> Path:
        """Held-back data or models: outside the repository, so agents can't read it, and readable only by runs
        that are allowed to see it."""
        return self.root / "heldout"


class Engine:
    def __init__(self, home: Path | str, *, agents: Callable[[], Agent], backend: JobBackend | None = None,
                 tournament: bool = False):
        self.home = Path(home).expanduser().resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.home / "autoresearch.db")
        self.backend = backend or LocalBackend(self.home / "runs")
        self.agents = agents
        self.listeners: list[Callable[[dict], None]] = []
        self.errors: list[str] = []
        self._inflight: dict[tuple, asyncio.Future] = {}
        self._wake: asyncio.Event | None = None  # set when the run should look at the queue again
        self._paused: str | None = None
        self._failed_streak: list[int] = []  # nodes whose agents failed since the last agent that succeeded
        self._pause_kind = "agents are"  # what is unavailable, for the end-of-run message
        self._hold = False  # the user paused: no new agents or merges until the next run
        # Hypotheses finished in a row without a supported result. It outlasts a run that ends, so a Doubt
        # (experiments only) doesn't restart agents after a saturation stop; Run and Ask reset it.
        self._dry = 0
        # The research map's stop: every direction went quiet, was redrawn once, and went quiet again.
        self._mapped = False
        self._quiet_redraw = False
        self._map_stopped = False
        self.rng = random.Random()  # Thompson draws; tests seed it
        self._waiting: set[int] = set()  # hypotheses whose agent waits for another agent's sub-hypothesis
        self._settled: asyncio.Condition | None = None  # notified whenever a staffed node finishes
        self.tool_server = ToolServer()  # started on demand by agents that run as separate processes
        self.gate = None  # limits.AgentGate: the cap on agents across all projects (set by the service)
        self.agents_working = 0  # this project's agents at work, for that cap
        self._merges_only = False  # a run that only merges: no agents start
        # Pick hypotheses by tournament (tournament.py) rather than by agents' own estimates. The service turns it
        # on for model-backed agents; scripted demos and older tests keep the estimate order.
        self.tournament = tournament
        self._rounds: dict[int, list[tuple[int, int]]] = {}  # a judging round's node -> the pairs it may judge
        self._evolved: dict[int, int] = {}  # a judging round's node -> hypotheses it evolved
        self._tournament_off: str | None = None  # why rounds stopped for this run (judging failed), if they did
        self._rounds_in_a_row = 0  # judging rounds staffed since the last hypothesis
        self.literature = SemanticScholar(self.home)
        self.lean = LeanChecker(self.home / "lean" / "mathproj", hidden=self.home)

    # ------------------------------------------------------------------ events

    def emit(self, pid: int, node_id: int | None, kind: str, message: str, data: dict | None = None) -> None:
        event = self.store.insert_event(pid, node_id, kind, message, data)
        log.info("[%s] %s", kind, message)
        for listener in self.listeners:
            listener(event)

    def _poke(self) -> None:
        """Have a running project re-check its queue now (new budget, question or Doubt), rather than
        when the next agent finishes."""
        if self._wake is not None:
            self._wake.set()

    # ---------------------------------------------------------------- projects

    def create_project(self, name: str, *, baseline: Path | str, contract: Contract, question: str, budget: int,
                       directions: Sequence[tuple[str, str]] = (), heldout: Path | str | None = None) -> int:
        baseline = Path(baseline)
        if not (baseline / MANIFEST).exists():
            raise EngineError(f"{baseline} has no {MANIFEST}")
        if heldout is not None:
            heldout = Path(heldout).expanduser()
            if not heldout.is_dir():
                raise EngineError(f"held-back folder not found: {heldout}")
            if heldout.resolve().is_relative_to(baseline.resolve()):
                raise EngineError("keep the held-back folder outside the baseline folder; anything in the baseline is "
                                  "copied into the repository, where agents can read it")
        if self.store.project_by_name(name):
            raise EngineError(f"a project named {name!r} already exists")
        clash = next((p["name"] for p in self.store.projects() if p["name"].lower() == name.lower()), None)
        if clash:  # its folder would be the same one on a case-insensitive disk
            raise EngineError(f"{clash!r} already uses this name (project names ignore upper and lower case)")
        root = self.home / "projects" / name
        if root.exists():  # e.g. "Toy" when "toy" exists, on a case-insensitive disk
            raise EngineError(f"a project folder named {name!r} already exists in {root.parent}")
        try:
            # All or nothing: a failed create must not leave a folder or row that blocks the name.
            try:
                repo = Repo.create(root / "repo", baseline)
            except (OSError, GitError) as e:  # e.g. a file it can't read, or a dangling symlink
                raise EngineError(f"couldn't copy {baseline} into a new project: {str(e)[:500]}") from e
            if heldout is not None:
                try:
                    shutil.copytree(heldout, root / "heldout", symlinks=False)
                except OSError as e:
                    raise EngineError(f"couldn't copy the held-back folder {heldout}: {str(e)[:500]}") from e
            with self.store.transaction():
                pid = self.store.create_project(name, str(repo.path), contract.to_json(), budget)
                self.store.add_version(pid, 0, repo.rev("main"), None, "baseline")
                rt = self.runtime(pid)
                self.emit(pid, None, "project", f"Project {name} created. Budget: {budget} agent{'s' if budget != 1 else ''} at once.")
                for name_, description in directions:  # drawn in the lead's brief; otherwise the root question draws them
                    self.add_direction(pid, name_, description, origin="brief")
                self.propose(rt, parent_id=None, kind=NodeKind.QUESTION, origin="root", text=question,
                             relevance=1.0, decisiveness=1.0, est_cost=0.0)
        except BaseException:
            shutil.rmtree(root, ignore_errors=True)
            raise
        return pid

    def runtime(self, pid: int) -> Runtime:
        row = self.store.project(pid)
        repo = Repo(row["repo_path"])
        return Runtime(pid, row["name"], repo.path.parent, repo, Contract.from_json(row["contract"]))

    def set_budget(self, pid: int, budget: int) -> None:
        """How many agents may work at once. Raising it staffs more now; lowering it lets agents
        already working finish, then staffs no more than the new number."""
        if budget < 1:
            raise EngineError("the budget is at least 1 agent")
        self.store.set_budget(pid, budget)
        self.emit(pid, None, "budget_set", f"Budget: {budget} agent{'s' if budget != 1 else ''} at once.")
        self._poke()

    def set_rank(self, pid: int, label: str, rank: int | None) -> None:
        """Manual reordering (dragging a node in the queue). Lower runs sooner."""
        node = self.store.node_by_label(pid, label)
        self.store.update_node(node.id, rank_override=rank)

    def drop_idea(self, pid: int, label: str) -> None:
        """Set a queued idea aside at the user's request (the queue's Drop). It's parked, not deleted."""
        try:
            node = self.store.node_by_label(pid, label)
        except KeyError:
            raise EngineError(f"no node {label}") from None
        if node.status != Status.QUEUED:
            raise EngineError(f"{label} isn't waiting in the queue ({node.status})")
        self.store.update_node(node.id, status=Status.PARKED, reason=DROPPED, rank_override=None)
        self.emit(pid, node.id, "dropped", f"{label} dropped from the queue by you")

    def propose(self, rt: Runtime, *, parent_id: int | None, kind: NodeKind, origin: str, text: str,
                hypothesis_type: str | None = None, relevance: float = 0.5, decisiveness: float = 0.5,
                est_cost: float = 1.0, dedup: bool = True, lever: str | None = None,
                direction_id: int | None = None, builds_on: list[str] | None = None) -> tuple[Node, Node | None]:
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
        lever = scheduler.normalize_lever(lever) if kind == NodeKind.HYPOTHESIS else None
        builds = self._builds_on(rt.project_id, builds_on) if kind == NodeKind.HYPOTHESIS else []
        original = self.store.find_original(rt.project_id, kind, normalized) if dedup else None
        if lever and not original and origin in ("hypothesize", "surprise", "evolve"):
            waiting = [n for n in self.store.nodes(rt.project_id, kind=NodeKind.HYPOTHESIS, status=Status.QUEUED)
                       if n.lever == lever]
            if len(waiting) >= MAX_QUEUED_PER_LEVER:
                raise ToolError(
                    f"the lever {lever!r} already has {len(waiting)} untested ideas waiting "
                    f"({', '.join(n.label for n in waiting)}). Propose a different lever, or one sweep that "
                    f"tests many settings of this one.")
        node = self.store.insert_node(
            project_id=rt.project_id, kind=str(kind), parent_id=parent_id, origin=origin, text=text,
            hypothesis_type=hypothesis_type, normalized=normalized, phase=str(INITIAL_PHASE[kind]),
            status=str(Status.DUPLICATE if original else Status.QUEUED),
            relevance=relevance, decisiveness=decisiveness, est_cost=est_cost,
            score=scheduler.score(relevance, decisiveness, est_cost), lever=lever, direction_id=direction_id,
            builds_on=json.dumps(builds) if builds else None,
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

    def resume(self, pid: int) -> bool:
        """Run, pressed while the run is still going: lift a pause or a saturation stop, so agents (and
        merges) start again now. False if neither was in force."""
        stopped = self._hold or self._saturated()
        self._hold = False
        self._restart_counts(pid)  # Run starts the count over, as a new run would
        if not stopped:
            return False
        self.emit(pid, None, "resumed", "Resumed: agents will start again.")
        self._poke()
        return True

    def ask(self, pid: int, question: str, parent_label: str | None = None) -> str:
        """The user adds a question anywhere in the graph. It is staffed like any other node."""
        rt = self.runtime(pid)
        parent = self.store.node_by_label(pid, parent_label) if parent_label else None
        node, original = self.propose(rt, parent_id=parent.id if parent else None, kind=NodeKind.QUESTION,
                                      origin="user", text=question, relevance=1.0, decisiveness=1.0, est_cost=0.0)
        self._restart_counts(pid)  # a new question is a new line of inquiry: staffing resumes even after a stop
        self._poke()
        return (original or node).label

    # ------------------------------------------------------------ research map

    def add_direction(self, pid: int, name: str, description: str = "", *, origin: str,
                      reason: str | None = None) -> Direction:
        name, description = " ".join(str(name).split()), " ".join(str(description).split())
        if not name:
            raise ToolError("a direction needs a name")
        if len(name) > 80:
            raise ToolError("keep a direction's name under 80 characters; put detail in the description")
        open_now = self.store.directions(pid, status=DirectionStatus.OPEN)
        for d in open_now:
            if scheduler.normalize_claim(d.name) == scheduler.normalize_claim(name):
                raise ToolError(f"{d.label} is already {d.name!r}")
        if origin == "redraw":
            mine = [d for d in self.store.directions(pid) if reason and d.reason == reason]
            if len(mine) >= scheduler.REDRAW_NEW_DIRECTIONS:
                raise ToolError(f"a redraw opens at most {scheduler.REDRAW_NEW_DIRECTIONS} directions, and this one "
                                f"has opened {', '.join(d.label for d in mine)}; keep the strongest ideas for later")
            if len(open_now) >= scheduler.MAX_OPEN_DIRECTIONS:
                raise ToolError(f"the map already has {len(open_now)} open directions, the most it holds; retire one "
                                f"that no longer makes sense (retire_direction) before opening another")
        d = self.store.insert_direction(pid, name, description, origin, reason)
        self.emit(pid, None, "direction", f"{d.label} opened: {d.name}",
                  {"direction": d.label, "name": d.name, "description": d.description, "origin": origin})
        self._poke()
        return d

    def retire_direction(self, pid: int, label: str, reason: str) -> Direction:
        """Close a direction. Its waiting ideas are parked (still visible), never deleted."""
        try:
            d = self.store.direction_by_label(pid, label)
        except KeyError:
            raise ToolError(f"there is no direction {label!r}") from None
        if d.status != DirectionStatus.OPEN:
            raise ToolError(f"{d.label} is already retired")
        reason = " ".join(str(reason).split()) or "no reason given"
        self.store.update_direction(d.id, status=str(DirectionStatus.RETIRED), reason=reason)
        parked = []
        for n in self.store.nodes(pid, status=Status.QUEUED):
            if n.direction_id == d.id:
                self.store.update_node(n.id, status=Status.PARKED, reason=f"{RETIRED}{d.label} was retired ({reason})")
                parked.append(n.label)
        note = f"; set aside {', '.join(parked)}" if parked else ""
        self.emit(pid, None, "direction_retired", f"{d.label} retired: {reason}{note}",
                  {"direction": d.label, "parked": parked})
        return d

    def retire_idea(self, pid: int, label: str, reason: str) -> None:
        """Set aside a waiting hypothesis that no longer fits main (say, it tunes code a merge removed)."""
        try:
            node = self.store.node_by_label(pid, label)
        except KeyError:
            raise ToolError(f"there is no node {label!r}") from None
        if node.kind != NodeKind.HYPOTHESIS or node.status != Status.QUEUED:
            raise ToolError(f"{node.label} is not a waiting hypothesis")
        reason = " ".join(str(reason).split()) or "no reason given"
        self.store.update_node(node.id, status=Status.PARKED, reason=f"{RETIRED}{reason}")
        self.emit(pid, node.id, "retired", f"{node.label} set aside: {reason}")

    def _root(self, pid: int) -> Node | None:
        return next((n for n in self.store.nodes(pid, kind=NodeKind.QUESTION) if n.origin == "root"), None)

    def _queue_redraw(self, rt: Runtime, why: str) -> Node | None:
        """Ask for the map to be redrawn, unless the project has no map or a redraw is already waiting."""
        pid = rt.project_id
        if not self.store.directions(pid):
            return None
        if any(n.origin == "redraw" and n.status in (Status.QUEUED, Status.ACTIVE)
               for n in self.store.nodes(pid, kind=NodeKind.QUESTION)):
            return None  # one at a time: two redraws side by side each open directions without seeing the other's
        root = self._root(pid)
        node, _ = self.propose(rt, parent_id=root.id if root else None, kind=NodeKind.QUESTION, origin="redraw",
                               text=f"Redraw the research map ({why})", relevance=1.0, decisiveness=1.0,
                               est_cost=0.0, dedup=False)
        return node

    def needs_novelty(self, rt: Runtime, node: Node) -> bool:
        """Whether concluding needs a novelty label. Improvements on a target metric don't: whether a number went
        up isn't a question of novelty."""
        row = self.store.prereg(node.id)
        typ = json.loads(row["body"]).get("type") if row else node.hypothesis_type
        return not (rt.contract.has_target and typ == HypothesisType.IMPROVEMENT)

    def _label_finding(self, rt: Runtime, node: Node, finding: Finding) -> None:
        """Attach the novelty label the hypothesis's agent gave when it concluded."""
        if not node.novelty:
            return
        label = json.loads(node.novelty)
        self.store.update_finding(finding.id, novelty=label["status"], novelty_note=label["note"],
                                  novelty_sources=json.dumps(label["sources"]))
        first = f" ({label['sources'][0]['title']})" if label["sources"] and label["status"] != "new" else ""
        self.emit(rt.project_id, node.id, "novelty", f"{finding.label} {NOVELTY_SAID[label['status']]}{first}",
                  {"finding": finding.label, "novelty": label["status"], "note": label["note"],
                   "sources": label["sources"]})

    def _ask_for_ideas(self, rt: Runtime, d: Direction) -> Node:
        """A direction with nothing waiting gets its own question, which proposes its next hypotheses."""
        root = self._root(rt.project_id)
        node, _ = self.propose(rt, parent_id=root.id if root else None, kind=NodeKind.QUESTION, origin="ideas",
                               text=f"Propose the next hypotheses for {d.label}: {d.name}", relevance=1.0,
                               decisiveness=1.0, est_cost=0.0, dedup=False, direction_id=d.id)
        return node

    def _restart_counts(self, pid: int) -> None:
        """Run or a new question starts the stop rules over: each direction gets a fresh run of tests."""
        self._dry = 0
        self._quiet_redraw = False
        self._map_stopped = False
        stamp = now()
        for d in self.store.directions(pid, status=DirectionStatus.OPEN):
            self.store.update_direction(d.id, reset_at=stamp)

    def _check_map(self, rt: Runtime) -> None:
        """When every open direction has gone quiet, redraw the map once. Quiet again after that: stop."""
        pid = rt.project_id
        directions = self.store.directions(pid)
        self._mapped = bool(directions)
        if not directions or self._map_stopped:
            return
        nodes = self.store.nodes(pid)
        if any(n.status in (Status.ACTIVE, Status.AWAITING_MERGE) for n in nodes):
            return  # work in progress may still pay off
        if any(n.kind == NodeKind.QUESTION and n.status == Status.QUEUED and n.direction_id is None for n in nodes):
            return  # the root question, the user's, or a redraw comes first
        live = [d for d in directions if d.status == DirectionStatus.OPEN]
        records = scheduler.direction_records(live, nodes)
        if not all(r.quiet for r in records.values()):
            return
        if not self._quiet_redraw:
            self._quiet_redraw = True
            self.emit(pid, None, "map_quiet", "Every direction has gone quiet, so the map will be redrawn once "
                                              "before the project stops.")
            self._queue_redraw(rt, "every direction has gone quiet")
        else:
            self._map_stopped = True

    def doubt(self, pid: int, finding_label: str, reason: str = "Doubt") -> None:
        """Queue a retest of an established finding on the current main. Call ``run`` to process it."""
        f = self.store.finding_by_label(pid, finding_label)
        if f.status != FindingStatus.ESTABLISHED:
            raise EngineError(f"{f.label} is {f.status}")
        self.store.enqueue_merge(pid, "doubt", node_id=f.node_id, finding_id=f.id, reason=reason)
        self.emit(pid, f.node_id, "doubt_queued", f"{f.label} queued for a Doubt retest")
        self._poke()

    def is_stale(self, pid: int, finding: Finding) -> bool:
        contract = self.runtime(pid).contract
        if not contract.has_target:
            return False  # each check runs its own config and code; other merges don't move what it measured
        current = self.store.current_version(pid)
        return finding.status == FindingStatus.ESTABLISHED and current - finding.measured_on_version >= contract.stale_after

    def ledger(self, rt: Runtime) -> list[dict]:
        """What agents may know about prior work. Validation numbers only."""
        entries: list[dict] = []
        directions = self.store.directions(rt.project_id)
        labels = {d.id: d.label for d in directions}
        for n in self.store.nodes(rt.project_id, kind=NodeKind.HYPOTHESIS):
            if n.status == Status.DUPLICATE:
                continue
            entry = {"label": n.label, "claim": n.text, "type": n.hypothesis_type, "status": n.status}
            if n.trial > 1:
                entry["trials"] = n.trial
                prereg = self.store.prereg(n.id)
                if prereg:
                    entry["latest_claim"] = json.loads(prereg["body"])["claim"]
            if n.origin == "fork" and n.parent_id:
                entry["sub_hypothesis_of"] = self.store.node(n.parent_id).label
            if n.direction_id:
                entry["direction"] = labels.get(n.direction_id)
            if n.surprise:
                entry["surprise"] = n.surprise
            if n.matches:
                entry["tournament"] = {"elo": round(n.elo), "matches": n.matches}
            if n.discovery:
                d = json.loads(n.discovery)
                entry.update(verdict=d["verdict"], metric=d["primary"]["metric"], effect=d["primary"]["effect"])
            if n.reason:
                entry["reason"] = n.reason
            if n.novelty and n.status != Status.MERGED:  # merged ones carry it on their finding
                label = json.loads(n.novelty)
                entry["prior_work"] = {"novelty": label["status"], "note": label["note"],
                                       "sources": [s.get("title") or s.get("url") for s in label.get("sources", [])]}
            entries.append(entry)
        for f in self.store.findings(rt.project_id):
            entries.append({"label": f.label, "finding": f.claim, "status": f.status, "metric": f.metric,
                            "effect": f.effect, "ci": [f.ci_low, f.ci_high], "measured_on": f"v{f.measured_on_version}",
                            **({"novelty": f.novelty, "novelty_note": f.novelty_note} if f.novelty else {})})
        for c in self.store.claims(rt.project_id):
            entries.append({"source": "external", "claim": c["claim"], "setting": c["setting"],
                            "effect": c["effect"], "citation": c["citation"]})
        for lever, r in sorted(scheduler.lever_records(self.store.nodes(rt.project_id)).items()):
            entries.append({"lever": lever, "tested": r.tested, "supported": r.wins, "waiting": r.queued,
                            "priority_factor": round(r.payoff, 2)})
        records = scheduler.direction_records(directions, self.store.nodes(rt.project_id))
        for d in directions:
            r = records[d.id]
            state = "retired" if d.status == DirectionStatus.RETIRED else ("quiet" if r.quiet else "open")
            entries.append({"direction": d.label, "name": d.name, "description": d.description, "state": state,
                            "tests": r.tests, "findings": r.findings, "confirmed_surprises": r.surprises,
                            "waiting": r.queued, "expected_payoff": round(r.mean, 2),
                            **({"retired_because": d.reason} if d.status == DirectionStatus.RETIRED else {})})
        return entries

    # ---------------------------------------------------------------- run loop

    async def run(self, pid: int, *, restart: bool = True, agents: bool = True) -> None:
        """Work the project until nothing more can happen: the queue is empty, or it was paused.

        ``restart`` is the user pressing Run: it lifts a saturation stop. A run started only to process a
        Doubt passes False, so it starts no agents if the last run stopped for saturation.
        """
        try:
            await self._run(pid, restart, agents)
        finally:
            self.agents_working = 0
            if self.gate is not None:
                self.gate.changed()
            await self.tool_server.stop()

    async def _run(self, pid: int, restart: bool = True, agents: bool = True) -> None:
        rt = self.runtime(pid)
        self._inflight = {}
        self._wake = asyncio.Event()
        self._settled = asyncio.Condition()
        self._waiting = set()
        self._paused = None
        self._failed_streak = []
        self._hold = not agents  # agents=False: merges only (a reopened hypothesis), as if paused otherwise
        self._merges_only = not agents
        self._tournament_off = None
        if restart:
            self._restart_counts(pid)
        saturated_noted = False
        self._recover(rt)
        try:
            await self._evaluate_pending_versions(rt)
        except ComputeUnavailable as e:  # main can't be scored until machines are back; nothing new starts
            self._compute_paused(rt, None, e)

        running: dict[asyncio.Task, tuple[str, int]] = {}
        merging = False
        while True:
            if not merging and (not self._hold or self._merges_only) and self._paused is None:
                item = self.store.next_merge_item(pid)
                if item is not None:  # experiments only: no agent, so not limited by the budget
                    self.store.set_merge_status(item["id"], "running")
                    running[asyncio.create_task(self._merge_item(rt, item))] = ("merge", item["id"])
                    merging = True

            budget = self.store.project(pid)["budget"]  # read each pass: it can change mid-run
            active = sum(1 for kind, ident in running.values() if kind == "node" and ident not in self._waiting)
            self._check_map(rt)
            if self._saturated() and not saturated_noted and not self._hold and (
                    self._mapped or self.store.nodes(pid, status=Status.QUEUED)):
                saturated_noted = True
                if self._mapped:
                    self.emit(pid, None, "saturated", "Stopping: every direction has gone quiet, even after redrawing "
                                                      "the map, so no new agents will start; work in progress will finish.")
                else:
                    self.emit(pid, None, "saturated", f"Stopping: the last {self._dry} tests found no improvement, so "
                                                      f"no new agents will start; work in progress will finish.")
            gated = False  # held back only by the cap across projects: wait for an agent to free up
            while active < budget and self._paused is None:
                # A sub-hypothesis another agent is waiting for comes first, even when paused or saturated: it is
                # work in progress.
                node = self._next_fork(pid)
                if node is None and not self._hold and not self._saturated():
                    node = self._next_node(pid, budget)
                if node is None:
                    break
                self.agents_working = active
                if self.gate is not None and not self.gate.allows():
                    gated = True
                    break
                self.store.update_node(node.id, status=Status.ACTIVE)
                self.emit(pid, node.id, "staffed", f"{node.label} staffed (score {node.score:.3g}): {node.text}")
                running[asyncio.create_task(self._work_node(rt, node.id))] = ("node", node.id)
                active += 1
            self.agents_working = active
            if not self._saturated():
                saturated_noted = False  # a question from the user resumed staffing

            if not running and not gated:
                break
            self._wake.clear()
            waker = asyncio.create_task(self._wake.wait())
            done, _ = await asyncio.wait([*running, waker], return_when=asyncio.FIRST_COMPLETED)
            waker.cancel()
            for task in done:
                if task is waker:
                    continue
                kind, ident = running.pop(task)
                if kind == "node" and self.gate is not None:
                    self.agents_working = max(0, self.agents_working - 1)
                    self.gate.changed()  # another project may be waiting for this agent
                if kind == "merge":
                    merging = False
                exc = task.exception()
                if isinstance(exc, ComputeUnavailable) and kind == "merge":
                    self.store.set_merge_status(ident, "pending")  # merges again once machines are back
                    self._compute_paused(rt, None, exc)
                elif exc is not None:
                    self._crashed(rt, kind, ident, exc)
                elif kind == "merge":
                    self.store.set_merge_status(ident, "done")
            async with self._settled:
                self._settled.notify_all()  # agents waiting for a sub-hypothesis look again

        n_findings = sum(f.status == FindingStatus.ESTABLISHED for f in self.store.findings(pid))
        summary = (f"{n_findings} established finding{'s' if n_findings != 1 else ''}; "
                   f"main is v{self.store.current_version(pid)}.")
        queued = len(self.store.nodes(pid, status=Status.QUEUED))
        waiting = f" {queued} idea{'s' if queued != 1 else ''} queued." if queued else ""
        if self._hold:
            kind, message = "held", f"Paused.{waiting} {summary} Press Run to continue."
        elif self._paused is not None:
            kind, message = "paused", (f"Paused: {self._pause_kind} unavailable ({self._paused.rstrip('. ')}).{waiting} "
                                       f"{summary} Run again once it's fixed.")
        elif self._saturated() and self._mapped:
            kind, message = "saturated", (f"Stopped: every direction went quiet (no finding or confirmed surprise in "
                                          f"its last {scheduler.QUIET_AFTER} tests, or no ideas left), and redrawing "
                                          f"the map didn't open a new one.{waiting} {summary} Ask a new question, or "
                                          f"press Run to give each direction {scheduler.QUIET_AFTER} more tests.")
        elif self._saturated() and queued:
            kind, message = "saturated", (f"Stopped: the last {self._dry} tests found no improvement, so the ideas "
                                          f"left look unlikely to pay off.{waiting} {summary} Ask a new question, or "
                                          f"press Run to test {SATURATED_AFTER} more.")
        else:
            kind, message = "idle", f"Idle: nothing left to run. {summary}"
        last = self.store.last_event(pid)
        if not (last and last["kind"] == kind and last["message"] == message):  # a rerun that found nothing new
            self.emit(pid, None, kind, message)

    def _saturated(self) -> bool:
        if self._mapped:
            return self._map_stopped
        return self._dry >= SATURATED_AFTER

    def _next_node(self, pid: int, budget: int) -> Node | None:
        """The next node to staff, in priority order.

        Ideas are generated on demand: a question the agents opened waits while
        enough untested ideas are already queued (questions from the user and
        the root question never wait).
        """
        if self.tournament:
            return self._next_ranked(pid, budget)
        nodes = self.store.nodes(pid)
        records = scheduler.lever_records(nodes)
        queued = [n for n in scheduler.order([n for n in nodes if n.status == Status.QUEUED], records) if self._ready(n)]
        hungry = scheduler.needs_ideas(queued, nodes, budget)
        eligible = [n for n in queued if hungry or not scheduler.waits_for_ideas(n)]
        directions = self.store.directions(pid)
        if not directions:
            return eligible[0] if eligible else None
        # With a research map: a manual rank still wins, and questions outside any direction (the root question,
        # the user's, map redraws) come first. Then results pick the direction.
        first = next((n for n in eligible if n.rank_override is not None
                      or (n.kind == NodeKind.QUESTION and n.direction_id is None)), None)
        if first is not None:
            return first
        drecs = scheduler.direction_records(directions, nodes)
        for d in scheduler.pick_directions(directions, drecs, self.rng):
            mine = [n for n in eligible if n.direction_id == d.id]
            if mine:
                return mine[0]
            if not any(n.direction_id == d.id and n.status in (Status.QUEUED, Status.ACTIVE) for n in nodes):
                return self._ask_for_ideas(self.runtime(pid), d)
        return next((n for n in eligible if n.direction_id is None), None)  # ideas from before the map

    # ------------------------------------------------------------ the tournament

    def _candidates(self, pid: int) -> list[Node]:
        """Waiting hypotheses the tournament ranks: ready to staff, not sub-hypotheses (their parent's agent
        waits for them), not placed by hand, not repairs of work already under way."""
        return [n for n in self.store.nodes(pid, kind=NodeKind.HYPOTHESIS, status=Status.QUEUED)
                if n.origin not in ("fork", "repair", "rebase") and n.rank_override is None and self._ready(n)]

    def _next_ranked(self, pid: int, budget: int) -> Node | None:
        """The next node to staff when the tournament picks hypotheses.

        In order: a node placed by hand; work already under way (a repair, or an improvement re-queued on the
        current main); the root question, the user's questions and map redraws; new ideas, but only while few
        are waiting; a judging round while a waiting hypothesis hasn't played enough; then the hypothesis with
        the best rating.
        """
        nodes = self.store.nodes(pid)
        queued = [n for n in nodes if n.status == Status.QUEUED and self._ready(n)]
        manual = sorted((n for n in queued if n.rank_override is not None), key=lambda n: (n.rank_override, n.id))
        if manual:
            return manual[0]
        resumed = next((n for n in queued if n.kind == NodeKind.HYPOTHESIS and n.origin in ("repair", "rebase")), None)
        if resumed:
            return resumed
        first = next((n for n in queued if n.kind == NodeKind.QUESTION and n.origin not in ("tournament", "ideas")
                      and not scheduler.waits_for_ideas(n)), None)
        if first:
            return first
        cands = self._candidates(pid)
        generating = sum(n.kind == NodeKind.QUESTION and n.status == Status.ACTIVE and n.origin != "tournament"
                         for n in nodes)
        if len(cands) + scheduler.IDEAS_PER_QUESTION * generating < tournament.low_water(budget):
            asked = next((n for n in queued if n.kind == NodeKind.QUESTION and n.origin != "tournament"), None)
            if asked:
                return asked
            directions = self.store.directions(pid)
            if directions and not generating:
                drecs = scheduler.direction_records(directions, nodes)
                for d in scheduler.pick_directions(directions, drecs, self.rng):
                    return self._ask_for_ideas(self.runtime(pid), d)
        ranked = tournament.staffable(cands)
        backlog = ranked and self._rounds_in_a_row >= tournament.ROUNDS_IN_A_ROW  # don't judge forever
        if self._tournament_off is None and tournament.needs_round(cands) and not backlog:
            judging = next((n for n in nodes if n.origin == "tournament" and n.status == Status.ACTIVE), None)
            if judging is None:
                round_node = self._queue_round(pid, cands)
                if round_node is not None:
                    self._rounds_in_a_row += 1
                    return round_node
        if ranked:
            self._rounds_in_a_row = 0
            return self._with_far_share(nodes, ranked, budget)
        if self._tournament_off is not None or len(cands) == 1:
            return max(cands, key=lambda n: (n.score, -n.id), default=None)
        return None  # a round is judging the newcomers; staff once it's done

    @staticmethod
    def _with_far_share(nodes: list[Node], ranked: list[Node], budget: int) -> Node:
        """The best-rated hypothesis, except that about one agent in three works on a far idea (one that builds on
        no finding) while one is waiting: the tournament favours ideas that extend what already worked, and a
        project that only mines its own findings rarely reaches a new kind of answer."""
        wanted = scheduler.far_slots(budget)
        working_far = sum(n.far and n.status == Status.ACTIVE for n in nodes)
        if working_far < wanted and not ranked[0].far:
            far = next((n for n in ranked if n.far), None)
            if far is not None:
                return far
        return ranked[0]

    def _tournament_node(self, pid: int) -> Node | None:
        return next((n for n in self.store.nodes(pid, kind=NodeKind.QUESTION) if n.origin == "tournament"), None)

    def _queue_round(self, pid: int, cands: list[Node]) -> Node | None:
        """Schedule one judging round: the project's tournament node, queued again with this round's pairs."""
        played = [(m["a_id"], m["b_id"]) for m in self.store.matches(pid)]
        pairs = tournament.pairings(cands, played)
        if not pairs:
            return None
        node = self._tournament_node(pid)
        if node is None:
            root = self._root(pid)
            node, _ = self.propose(self.runtime(pid), parent_id=root.id if root else None, kind=NodeKind.QUESTION,
                                   origin="tournament", dedup=False, relevance=1.0, decisiveness=1.0, est_cost=0.0,
                                   text="Hypothesis tournament: rank the waiting hypotheses by pairwise judgment")
        elif node.status != Status.QUEUED:
            self.store.update_node(node.id, status=Status.QUEUED, phase=str(Phase.SURVEY), reason=None)
        self._rounds[node.id] = [(a.id, b.id) for a, b in pairs]
        return self.store.node(node.id)

    async def _judge_round(self, rt: Runtime, node_id: int) -> None:
        """One round of the tournament: an agent judges this round's matches, may set aside a flawed hypothesis,
        evolve a better one and update the meta-review. Then the lowest-rated ideas beyond the cap are set aside."""
        pid = rt.project_id
        pairs = self._rounds.get(node_id)
        if not pairs:  # an interrupted round re-queued by recovery: schedule it afresh
            played = [(m["a_id"], m["b_id"]) for m in self.store.matches(pid)]
            pairs = [(a.id, b.id) for a, b in tournament.pairings(self._candidates(pid), played)]
            self._rounds[node_id] = pairs
        self._evolved[node_id] = 0
        node = self.store.node(node_id)
        self._phase(rt, node_id, Phase.JUDGE)
        self.emit(pid, node_id, "round", f"{node.label}: judging {len(pairs)} matches",
                  {"pairs": [[self.store.node(a).label, self.store.node(b).label] for a, b in pairs]})
        wt = rt.worktrees / node.label  # a read-only look at the current main
        rt.repo.add_worktree(wt, rt.repo.rev("main"), detach=True)
        before = len(self.store.matches(pid))
        failed = None
        try:
            ctx = self._context(rt, self.store.node(node_id), worktree=wt, agent_dir=self._agent_dir(rt, node),
                                matches=self._match_cards(rt, pairs), standings=self._standings(pid))
            await self._agent(self.agents(), Phase.JUDGE, ctx, AgentTools(self, rt, node_id, Phase.JUDGE))
        except AgentFailed as e:
            failed = str(e)
        finally:
            rt.repo.remove_worktree(wt)
            self._rounds.pop(node_id, None)
        judged = len(self.store.matches(pid)) - before
        parked = self._prune(rt)
        if judged == 0:
            self._tournament_off = failed or "the round judged no matches"
            self.emit(pid, node_id, "tournament_off",
                      f"The tournament judged nothing this round ({self._tournament_off}), so for the rest of this run "
                      f"hypotheses are staffed by their agents' estimates.")
        parts = [f"judged {judged} of {len(pairs)} matches"]
        if self._evolved.get(node_id):
            parts.append(f"evolved {self._evolved[node_id]}")
        if parked:
            parts.append(f"set aside {', '.join(parked)}")
        leader = tournament.staffable(self._candidates(pid))
        if leader:
            parts.append(f"{leader[0].label} leads at {leader[0].elo:.0f}")
        self._phase(rt, node_id, Phase.DONE, status=Status.DONE, reason="; ".join(parts))

    def _match_cards(self, rt: Runtime, pairs: list[tuple[int, int]]) -> list[dict]:
        labels = {d.id: d for d in self.store.directions(rt.project_id)}
        records = scheduler.lever_records(self.store.nodes(rt.project_id))
        drecs = scheduler.direction_records(list(labels.values()), self.store.nodes(rt.project_id))

        def card(n: Node) -> dict:
            d = labels.get(n.direction_id)
            lever = records.get(n.lever) if n.lever else None
            return {"label": n.label, "claim": n.text, "type": n.hypothesis_type, "origin": n.origin,
                    "direction": f"{d.label} {d.name}" if d else None,
                    "direction_record": ({"tests": drecs[d.id].tests, "findings": drecs[d.id].findings}
                                         if d else None),
                    "lever": n.lever, "lever_record": ({"tested": lever.tested, "supported": lever.wins}
                                                       if lever else None),
                    "elo": round(n.elo), "matches": n.matches,
                    "estimates": {"relevance": n.relevance, "decisiveness": n.decisiveness, "cost": n.est_cost}}
        return [{"a": card(self.store.node(a)), "b": card(self.store.node(b))} for a, b in pairs]

    def _standings(self, pid: int) -> list[dict]:
        return [{"label": n.label, "elo": round(n.elo), "matches": n.matches}
                for n in sorted(self._candidates(pid), key=lambda n: (-n.elo, n.id)) if n.matches]

    def record_match(self, rt: Runtime, round_id: int, a: str, b: str, winner: str, rationale: str,
                     flaws: dict[str, str] | None = None) -> dict:
        """One judgment from a round's judge: update both ratings, and set aside a loser with a fatal flaw."""
        pid = rt.project_id
        try:
            na, nb = self.store.node_by_label(pid, a), self.store.node_by_label(pid, b)
        except KeyError as e:
            raise ToolError(str(e)) from None
        pairs = self._rounds.get(round_id, [])
        if frozenset((na.id, nb.id)) not in {frozenset(p) for p in pairs}:
            raise ToolError(f"{a} vs {b} isn't one of this round's matches")
        if any(m["round_id"] == round_id and {m["a_id"], m["b_id"]} == {na.id, nb.id} for m in self.store.matches(pid)):
            raise ToolError(f"{a} vs {b} is already judged")
        rationale = " ".join(str(rationale).split())
        if len(rationale) < 20:
            raise ToolError("give the rationale: why the winner should be tested first (correctness, value, "
                            "novelty, feasibility)")
        winner = str(winner).strip()
        if winner not in (a, b, "tie"):
            raise ToolError(f"winner must be {a}, {b} or 'tie'")
        score_a = 1.0 if winner == a else 0.0 if winner == b else 0.5
        ra, rb = tournament.update(na.elo, nb.elo, score_a)
        self.store.insert_match(pid, round_id, na.id, nb.id, None if winner == "tie" else (na if winner == a else nb).id,
                                rationale, na.elo, nb.elo)
        self.store.update_node(na.id, elo=ra, matches=na.matches + 1)
        self.store.update_node(nb.id, elo=rb, matches=nb.matches + 1)
        said = f"{a} and {b} tie" if winner == "tie" else f"{winner} beats {b if winner == a else a}"
        self.emit(pid, na.id, "match", f"{said} ({a} {na.elo:.0f}→{ra:.0f}, {b} {nb.elo:.0f}→{rb:.0f}): {rationale}",
                  {"a": a, "b": b, "winner": winner, "elo": {a: ra, b: rb}})
        set_aside = []
        for label, flaw in (flaws or {}).items():
            flaw = " ".join(str(flaw).split())
            if not flaw or label == winner or label not in (a, b):
                continue  # only a hypothesis that didn't win can be set aside for a flaw
            n = self.store.node_by_label(pid, label)
            if n.status == Status.QUEUED:
                self.store.update_node(n.id, status=Status.PARKED, reason=f"{RETIRED}the tournament found a flaw: {flaw}")
                self.emit(pid, n.id, "retired", f"{label} set aside by the tournament: {flaw}")
                set_aside.append(label)
        return {"elo": {a: round(ra), b: round(rb)}, **({"set_aside": set_aside} if set_aside else {})}

    def _builds_on(self, pid: int, labels: list[str] | None) -> list[str]:
        """Validate the findings an idea says it builds on: labels of this project's findings, e.g. ['F1']."""
        if labels is None:
            return []
        if not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
            raise ToolError("builds_on must be a list of finding labels, e.g. ['F1', 'F3'], or [] for none")
        known = {f.label for f in self.store.findings(pid)}
        out = []
        for raw in labels:
            label = raw.strip().upper()
            if label not in known:
                raise ToolError(f"{raw!r} is not a finding of this project; known findings: "
                                f"{', '.join(sorted(known)) or 'none yet'}")
            if label not in out:
                out.append(label)
        return out

    def evolve(self, rt: Runtime, round_id: int, claim: str, parents: list[str], **kw) -> str:
        """A better hypothesis the judge built from what won: combined, sharpened or simplified."""
        if self._evolved.get(round_id, 0) >= EVOLVE_PER_ROUND:
            raise ToolError(f"at most {EVOLVE_PER_ROUND} evolved hypotheses per round")
        try:
            sources = [self.store.node_by_label(rt.project_id, p) for p in parents]
        except KeyError as e:
            raise ToolError(str(e)) from None
        if not sources or any(n.kind != NodeKind.HYPOTHESIS for n in sources):
            raise ToolError("name the hypotheses it evolves from (e.g. ['H3', 'H7'])")
        first = sources[0]
        kw.setdefault("direction_id", first.direction_id)
        if kw.get("builds_on") is None:  # an evolved idea builds on whatever its parents did
            inherited = sorted({x for n in sources for x in json.loads(n.builds_on or "[]")})
            kw["builds_on"] = inherited
        node, original = self.propose(rt, parent_id=first.parent_id, kind=NodeKind.HYPOTHESIS, origin="evolve",
                                      text=claim, **kw)
        if original:
            raise ToolError(f"that is the same claim as {original.label}")
        self._evolved[round_id] = self._evolved.get(round_id, 0) + 1
        self.emit(rt.project_id, node.id, "evolved", f"{node.label} evolved from {', '.join(parents)}")
        return node.label

    def _prune(self, rt: Runtime) -> list[str]:
        """Keep the queue bounded: set aside the lowest-rated ideas beyond the cap."""
        pid = rt.project_id
        cap = tournament.queue_cap(self.store.project(pid)["budget"])
        out = []
        for n in tournament.to_set_aside(self._candidates(pid), cap):
            self.store.update_node(n.id, status=Status.PARKED,
                                   reason=f"{RETIRED}lost the tournament: rated {n.elo:.0f} after {n.matches} matches, "
                                          f"below the {cap} best waiting ideas")
            self.emit(pid, n.id, "retired", f"{n.label} set aside: rated {n.elo:.0f} after {n.matches} matches, below "
                                            f"the {cap} best waiting ideas")
            out.append(n.label)
        return out

    def _next_fork(self, pid: int) -> Node | None:
        """A queued sub-hypothesis whose parent is being worked: its parent's agent will wait for it."""
        for n in self.store.nodes(pid, kind=NodeKind.HYPOTHESIS, status=Status.QUEUED):
            parent = self._fork_parent(n)
            if parent is not None and parent.status == Status.ACTIVE:
                return n
        return None

    def _ready(self, node: Node) -> bool:
        """A node waits while any ancestor hypothesis is undecided, so it builds on the result. A sub-hypothesis
        doesn't: its parent is waiting for it."""
        if node.origin == "fork":
            return True
        parent_id = node.parent_id
        while parent_id is not None:
            parent = self.store.node(parent_id)
            if parent.kind == NodeKind.HYPOTHESIS and parent.status in (Status.ACTIVE, Status.AWAITING_MERGE):
                return False
            parent_id = parent.parent_id
        return True

    def _recover(self, rt: Runtime) -> None:
        """Clean up after an interrupted run, and re-queue nodes that were waiting on an agent. A sub-hypothesis
        that was open is set aside: its parent starts over and forks again if it still needs it."""
        for node in self.store.nodes(rt.project_id, kind=NodeKind.QUESTION):
            if node.origin == "novelty" and node.status in (Status.ACTIVE, Status.QUEUED):  # from before they retired
                self.store.update_node(node.id, status=Status.PARKED,
                                       reason="retired: each hypothesis's own agent now checks prior work")
        for node in self.store.nodes(rt.project_id, kind=NodeKind.HYPOTHESIS):
            if node.origin == "fork" and node.status in (Status.ACTIVE, Status.QUEUED):
                self.store.update_node(node.id, status=Status.PARKED,
                                       reason="interrupted; its parent starts over and forks again if it needs it")
        for node in self.store.nodes(rt.project_id, status=Status.ACTIVE):
            self.store.update_node(node.id, status=Status.PARKED, reason=f"{WAITING}interrupted before finishing")
        waiting = [n for n in self.store.nodes(rt.project_id, status=Status.PARKED)
                   if n.reason and n.reason.startswith(WAITING)]
        redraws = [n for n in waiting if n.kind == NodeKind.QUESTION and n.origin == "redraw"]
        for node in redraws[:-1]:  # an interruption can leave several; the newest one reads the whole map anyway
            self.store.update_node(node.id, reason=f"superseded by {redraws[-1].label}: one redraw at a time")
        for node in waiting:
            if node not in redraws[:-1]:
                self._requeue(rt, node)

    def _requeue(self, rt: Runtime, node: Node) -> None:
        """Start a node over from its first phase. Its children, if any, stay."""
        rt.repo.remove_worktree(rt.worktrees / node.label)
        if node.branch:
            rt.repo.delete_branch(node.branch)
        self.store.delete_prereg(node.id)
        self.store.delete_trials(node.id)
        self.store.update_node(
            node.id, phase=str(INITIAL_PHASE[NodeKind(node.kind)]), status=Status.QUEUED, reason=None,
            branch=None, baseline_commit=None, prereg_commit=None, treatment_commit=None, seeds_used=0,
            verdict=None, discovery=None, analysis=None, agent_session=None, surprise=None, tested_at=None,
            trial=1, trial_start=None, worktree=None, novelty=None,
        )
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
                try:
                    await self._work_hypothesis(rt, node_id)
                finally:
                    self._count_test(node_id)
        except AgentFailed as e:
            node = self.store.node(node_id)
            if node.status == Status.ACTIVE:  # after a verdict, the platform's status stands
                self.store.update_node(node_id, status=Status.PARKED, reason=str(e))
            self.emit(rt.project_id, node_id, "agent_failed", f"{node.label}: {e}")
            self._failed_streak.append(node_id)
            if len(self._failed_streak) >= FAILURES_TO_PAUSE:
                self._pause_after_failures(rt, e)
        except (AgentPaused, ComputeUnavailable) as e:
            node = self.store.node(node_id)
            if node.status == Status.ACTIVE:
                self.store.update_node(node_id, status=Status.PARKED, reason=f"{WAITING}{e}")
            if isinstance(e, ComputeUnavailable):
                self._compute_paused(rt, node_id, e)
            elif self._paused is None:
                self._paused, self._pause_kind = str(e), "agents are"
                self.emit(rt.project_id, node_id, "paused",
                          f"Agents are unavailable, so new work is on hold: {str(e).rstrip('. ')}. Run again once it's "
                          f"fixed; waiting nodes are re-queued then.")

    def _pause_after_failures(self, rt: Runtime, e: Exception) -> None:
        """Several agents failed in a row: hold new work, and re-queue those nodes on the next run instead of
        setting them aside."""
        streak, self._failed_streak = self._failed_streak, []
        for nid in streak:
            n = self.store.node(nid)
            if n.status == Status.PARKED and (n.reason or "").startswith("agent failed") and not n.verdict:
                self.store.update_node(nid, reason=f"{WAITING}{n.reason}")
        if self._paused is None:
            labels = ", ".join(self.store.node(nid).label for nid in streak)
            self._paused, self._pause_kind = f"{len(streak)} agents failed in a row ({labels}); last: {e}", "agents are"
            self.emit(rt.project_id, None, "paused",
                      f"{len(streak)} agents failed in a row ({labels}), so new work is on hold: the provider may be "
                      f"out of usage or unreachable. Last error: {str(e)[:300]}. Run again once it's fixed; "
                      f"those nodes are re-queued then.")

    def _compute_paused(self, rt: Runtime, node_id: int | None, e: Exception) -> None:
        if self._paused is None:
            self._paused, self._pause_kind = str(e), "machines are"
            self.emit(rt.project_id, node_id, "paused",
                      f"Cloud machines are unavailable, so new work is on hold: {str(e).rstrip('. ')}. Run again once "
                      f"it's fixed; waiting work is re-queued then.")

    def _count_test(self, node_id: int) -> None:
        """Track tests in a row that found nothing, for the saturation stop."""
        node = self.store.node(node_id)
        if (node.reason or "").startswith(SET_ASIDE) and not node.verdict:
            return  # dropped before anything ran: not a test, so it neither quiets a direction nor counts as dry
        if node.verdict or node.status == Status.CLOSED:
            self.store.update_node(node_id, tested_at=now())  # orders tests for the research map's quiet rule
        if node.verdict == Verdict.SUPPORTED:
            self._dry = 0
        elif node.verdict or node.status == Status.CLOSED:
            self._dry += 1  # refuted, inconclusive, or the change never ran: an agent spent, nothing found

    async def _agent(self, agent: Agent, phase: Phase, ctx: Context, tools: AgentTools) -> None:
        try:
            await agent.work(phase, ctx, tools)
            self._failed_streak.clear()
        except AgentUnavailable as e:
            raise AgentPaused(str(e)) from e
        except Exception as e:
            raise AgentFailed(f"agent failed during {phase}: {e!r}") from e

    def _phase(self, rt: Runtime, node_id: int, to: Phase, **fields) -> None:
        node = self.store.node(node_id)
        check_transition(node.kind, node.phase, to)
        self.store.update_node(node_id, phase=str(to), **fields)
        self.emit(rt.project_id, node_id, "phase", f"{node.label}: {node.phase} -> {to}",
                  {"from": str(node.phase), "to": str(to)}
                  | ({"trial": node.trial} if node.kind == NodeKind.HYPOTHESIS else {}))

    def _context(self, rt: Runtime, node: Node, **extra) -> Context:
        prereg = self.store.prereg(node.id)
        return Context(
            project=rt.name, node=node.label, kind=node.kind, text=node.text, hypothesis_type=node.hypothesis_type,
            baseline_version=self.store.current_version(rt.project_id), contract=rt.contract,
            ledger=self.ledger(rt), preregistration=json.loads(prereg["body"]) if prereg else None,
            directions=[{"label": d.label, "name": d.name, "description": d.description}
                        for d in self.store.directions(rt.project_id, status=DirectionStatus.OPEN)],
            direction=next(({"label": d.label, "name": d.name, "description": d.description}
                            for d in self.store.directions(rt.project_id) if d.id == node.direction_id), None),
            origin=node.origin, background=self._background(rt.project_id), compute=self._compute(),
            meta_review=self.store.project(rt.project_id)["meta_review"] or "",
            repair=self._repair_note(node),
            **(self._lineage(node) if node.kind == NodeKind.HYPOTHESIS else {}), **extra,
        )

    def _repair_note(self, node: Node) -> dict | None:
        """What a repair hypothesis is fixing: the hypothesis whose confirmation runs broke, and how."""
        if node.origin != "repair" or not node.parent_id:
            return None
        failed = self.store.node(node.parent_id)
        return {"from": failed.label, "problem": (failed.reason or "").split("; sent back")[0],
                "discovery": json.loads(failed.discovery).get("reason") if failed.discovery else None}

    def _compute(self) -> str:
        describe = getattr(self.backend, "describe", None)
        return describe() if describe else ""

    def _lineage(self, node: Node) -> dict:
        """A hypothesis's trials so far, its sub-hypotheses, and the hypothesis it merges back into."""
        trials = []
        for t in self.store.trials(node.id):
            d = json.loads(t["discovery"]) if t["discovery"] else {}
            trials.append({"trial": t["n"], "claim": t["claim"], "verdict": t["verdict"],
                           "reason": d.get("reason"), "analysis": t["analysis"], "then": t["outcome"]})
        children = []
        for c in self.store.nodes(node.project_id, kind=NodeKind.HYPOTHESIS):
            if c.parent_id == node.id and c.origin == "fork":
                f = self.store.finding_for_node(c.id)
                children.append({"label": c.label, "claim": c.text, "status": c.status, "reason": c.reason,
                                 "trials": c.trial, **({"finding": f.label} if f else {})})
        parent = self._fork_parent(node)
        return {"trial": node.trial, "trials": trials, "children": children,
                "parent": parent.label if parent else None}

    def worktree(self, rt: Runtime, node: Node) -> Path:
        """The folder a hypothesis is worked in: its own, or the one its parent's agent works in for a fork it
        works itself (the agent keeps one working directory, so its session carries over)."""
        return rt.worktrees / (node.worktree or node.label)

    def _fork_parent(self, node: Node) -> Node | None:
        if node.origin != "fork" or node.parent_id is None:
            return None
        parent = self.store.node(node.parent_id)
        return parent if parent.kind == NodeKind.HYPOTHESIS else None

    def merge_target(self, node: Node) -> str:
        parent = self._fork_parent(node)
        return parent.label if parent else "main"

    def _background(self, pid: int) -> str:
        from .lead import background_text, brief_of  # lead imports the agent tooling; keep engine importable alone

        row = self.store.draft_for_project(pid)
        return background_text(brief_of(row)) if row is not None else ""

    def _prereg(self, node_id: int) -> Preregistration:
        row = self.store.prereg(node_id)
        if row is None:
            raise EngineError(f"node {node_id} has no pre-registration")
        return Preregistration.from_json(row["body"])

    async def _work_question(self, rt: Runtime, node_id: int) -> None:
        if self.store.node(node_id).origin == "tournament":
            await self._judge_round(rt, node_id)
            return
        agent = self.agents()
        node = self.store.node(node_id)
        wt = rt.worktrees / node.label  # a read-only look at the current main
        rt.repo.add_worktree(wt, rt.repo.rev("main"), detach=True)
        try:
            ctx = dict(worktree=wt, agent_dir=self._agent_dir(rt, node))
            await self._agent(agent, Phase.SURVEY, self._context(rt, node, **ctx), AgentTools(self, rt, node_id, Phase.SURVEY))
            redraw = node.origin == "redraw"
            before = {d.id: d.status for d in self.store.directions(rt.project_id)}
            if redraw or (node.origin == "root" and not before):
                self._phase(rt, node_id, Phase.MAP)
                await self._agent(agent, Phase.MAP, self._context(rt, self.store.node(node_id), **ctx),
                                  AgentTools(self, rt, node_id, Phase.MAP))
            if not redraw:
                self._phase(rt, node_id, Phase.HYPOTHESIZE)
                await self._agent(agent, Phase.HYPOTHESIZE, self._context(rt, self.store.node(node_id), **ctx),
                                  AgentTools(self, rt, node_id, Phase.HYPOTHESIZE))
        finally:
            rt.repo.remove_worktree(wt)
        after = self.store.directions(rt.project_id)
        opened = [d.label for d in after if d.id not in before]
        retired = [d.label for d in after if d.status == DirectionStatus.RETIRED and before.get(d.id) == DirectionStatus.OPEN]
        children = [n for n in self.store.nodes(rt.project_id) if n.parent_id == node_id and n.kind == NodeKind.HYPOTHESIS]
        parts = [f"opened {', '.join(opened)}" if opened else "", f"retired {', '.join(retired)}" if retired else ""]
        if not redraw:
            parts.append(f"proposed {len(children)} hypotheses")
        reason = "; ".join(p for p in parts if p) or "left the map as it was"
        self._phase(rt, node_id, Phase.DONE, status=Status.DONE, reason=reason)

    def _agent_dir(self, rt: Runtime, node: Node) -> Path:
        path = rt.root / "agents" / node.label
        path.mkdir(parents=True, exist_ok=True)
        return path

    async def smoke_test(self, rt: Runtime, tree: Path, config: str | None = None) -> tuple[bool, str]:
        smoke = getattr(self.backend, "smoke", None)
        if smoke is None:
            return True, "this backend has no smoke test"
        return await smoke(tree, config=config)

    async def _work_hypothesis(self, rt: Runtime, node_id: int, *, agent: Agent | None = None,
                               shared: Path | None = None) -> None:
        """Work a hypothesis: trials until its agent concludes, abandons it, or makes no move.

        ``agent`` and ``shared`` are set for a sub-hypothesis its parent's agent works itself: same agent (so
        the same session), same working folder, its own branch.
        """
        node = self.store.node(node_id)
        agent = agent or self.agents()
        parent = self._fork_parent(node)
        base = node.baseline_commit or rt.repo.rev(parent.branch if parent and parent.branch else "main")
        branch = f"h/{node.label}"
        start = node.start_commit or base  # a repair starts from the code that failed
        rt.repo.create_branch(branch, start)
        if shared is not None:
            wt = shared
            rt.repo.switch(wt, branch)
        else:
            wt = rt.worktrees / node.label
            rt.repo.add_worktree(wt, branch)
        self.store.update_node(node_id, branch=branch, baseline_commit=base, trial_start=start, trial=1,
                               worktree=wt.name)
        adir = self._agent_dir(rt, node)
        try:
            while True:
                outcome = await self._trial(rt, node_id, agent, wt, adir)
                if outcome.get("set_aside"):
                    break
                if not await self._next_move(rt, node_id, agent, wt, adir, outcome):
                    break
        finally:
            if shared is None:
                rt.repo.remove_worktree(wt)

    async def _trial(self, rt: Runtime, node_id: int, agent: Agent, wt: Path, adir: Path) -> dict:
        """One pre-registered experiment: design, run, verdict, and an analysis if the result surprised.

        Returns what CONCLUDE needs: the verdict and seeds, or the problem that stopped the trial, and whether the
        analysis flagged the check as flawed.
        """
        pid = rt.project_id
        node = self.store.node(node_id)
        version = self.store.current_version(pid)
        base = node.baseline_commit

        def stopped(problem: str, **fields) -> dict:
            self._phase(rt, node_id, Phase.CONCLUDE, **fields)
            return {"result": None, "problem": problem, "flagged": None, "seeds": []}

        # DESIGN: the agent locks a pre-registration, then changes code.
        design = AgentTools(self, rt, node_id, Phase.DESIGN)
        await self._agent(agent, Phase.DESIGN, self._context(rt, node, worktree=wt, agent_dir=adir), design)
        if design.move:  # set aside before anything was locked: usually prior work already answers it
            self._set_aside(rt, node_id, wt, design.move[1])
            return {"set_aside": True}
        problem = self._check_frozen(rt, node_id, wt)
        if problem:
            return stopped(problem)

        # RUN: the platform runs the frozen commit against the code the hypothesis branched from.
        treatment = rt.repo.rev(node.branch)
        self._phase(rt, node_id, Phase.RUN, treatment_commit=treatment)
        prereg = self._prereg(node_id)
        sweep, arms = None, None
        if prereg.kind == "proof":
            self.emit(pid, node_id, "running", f"{node.label}: checking {prereg.check['theorem']} in Lean "
                                               f"({prereg.check['file']})")
        elif prereg.kind != "improvement":
            made = self._arms(rt, self.store.node(node_id), treatment, prereg)
            if isinstance(made, str):
                return stopped(made)
            arms = {"treatment": made[0], "control": made[1]}
            what = ("treatment vs control" if prereg.kind == "comparison" else "the check")
            self.emit(pid, node_id, "running", f"{node.label}: {what}, {prereg.runs_text()} ({prereg.metric})")
        elif prereg.sweep:
            n = len(prereg.sweep["conditions"])
            self.emit(pid, node_id, "running", f"{node.label}: sweep of {n} settings, {prereg.runs_text()} each, vs v{version} ({base[:8]})")
            best, sweep, problem = await self._sweep(rt, node, treatment, base, prereg)
            if best is None:
                self.emit(pid, node_id, "sweep_failed", f"{node.label}: {problem}", {"sweep": sweep})
                return stopped(problem)
            chosen = sweep["conditions"][sweep["chosen"]]
            if best != treatment:
                rt.repo.fast_forward(wt, best)  # the branch now holds the code that will be judged and merged
            treatment = best
            self.store.update_node(node_id, treatment_commit=treatment)
            self.emit(pid, node_id, "sweep", f"{node.label}: best of {n} settings was {chosen['label']} "
                                             f"({prereg.metric} improvement {chosen['effect']:.4g}); judging it alone", sweep)
        else:
            self.emit(pid, node_id, "running", f"{node.label}: {prereg.runs_text()}, {treatment[:8]} vs v{version} ({base[:8]})")
        # A comparison judges its two conditions; a computation, its one; an improvement, the change vs its base.
        judged, against = (arms["treatment"], arms["control"]) if arms else (treatment, base)
        result, problem, seeds = await self._decide(rt, node, judged, against, prereg, fresh=False)
        if result is None:
            return stopped(problem, seeds_used=len(seeds))
        prediction = self._check_prediction(rt, prereg, judged, against, seeds)
        if prediction and prediction["surprising"]:
            prediction["confirmation"] = await self._confirm_surprise(rt, node, prereg, judged, against,
                                                                      prediction, prereg.seeds)
            self.store.update_node(node_id, surprise="confirmed" if prediction["confirmation"]["confirmed"]
                                   else "unconfirmed")
        discovery = (result.to_dict() | {"prediction": prediction} | ({"sweep": sweep} if sweep else {})
                     | ({"check": prereg.check, "arms": arms} if arms else {})
                     | {"evidence": prereg.evidence or "statistical",
                        "confirmation": self._needs_confirmation(self.store.node(node_id), prereg) or None})
        self.store.update_node(node_id, verdict=str(result.verdict), discovery=json.dumps(discovery),
                               seeds_used=len(seeds))
        self.emit(pid, node_id, "verdict", f"{node.label} {result.verdict}: {result.reason}",
                  result.to_dict() | {"trial": node.trial})

        # ANALYZE: an agent reads the results only if they surprised it; surprises become new hypotheses.
        self._phase(rt, node_id, Phase.ANALYZE)
        node = self.store.node(node_id)
        confirmed = bool(prediction and prediction.get("confirmation", {}).get("confirmed"))
        flagged = None
        if prediction is None or confirmed:
            outside = [m for m in (prediction or {}).get("metrics", []) if m["outside"]]
            analyze = AgentTools(self, rt, node_id, Phase.ANALYZE)
            await self._agent(agent, Phase.ANALYZE,
                              self._context(rt, node, worktree=wt, agent_dir=adir, verdict=result.to_dict(),
                                            surprises=outside if prediction else None),
                              analyze)
            flagged = analyze.flagged
        else:
            text = self._expected_analysis(result, prediction, sweep)
            self.store.update_node(node_id, analysis=text)
            self.emit(pid, node_id, "as_predicted", f"{node.label}: {text}")
        self._phase(rt, node_id, Phase.CONCLUDE)
        return {"result": result, "problem": None, "flagged": flagged, "seeds": seeds}

    async def _next_move(self, rt: Runtime, node_id: int, agent: Agent, wt: Path, adir: Path, outcome: dict) -> bool:
        """CONCLUDE: the agent picks the hypothesis's next move. True means run another trial.

        With no move the platform applies the verdict as it stands (after waiting for any sub-hypothesis
        another agent is working, and asking again once they're done).
        """
        result = outcome["result"]
        while True:
            node = self.store.node(node_id)
            tools = AgentTools(self, rt, node_id, Phase.CONCLUDE)
            tools.flagged = outcome["flagged"]
            ctx = self._context(rt, node, worktree=wt, agent_dir=adir,
                                verdict=result.to_dict() if result else None, problem=outcome["problem"],
                                flagged=outcome["flagged"])
            await self._agent(agent, Phase.CONCLUDE, ctx, tools)
            move, why = tools.move or (None, "")
            if tools.self_fork:
                child = self.store.node_by_label(rt.project_id, tools.self_fork)
                await self._work_fork(rt, node_id, child.id, agent, wt)
                continue  # pick this hypothesis's next move again, now with the sub-hypothesis's result
            if move == "refine":
                self._next_trial(rt, node_id, wt, why)
                return True
            if move == "abandon":
                self._park_forks(rt, node_id, f"its parent {node.label} was abandoned")
                self._phase(rt, node_id, Phase.DONE, status=Status.CLOSED, reason=f"abandoned: {why}")
                self.emit(rt.project_id, node_id, "closed", f"{node.label} closed: abandoned: {why}")
                return False
            if self._open_forks(node_id):
                await self._wait_forks(rt, node_id)
                self._merge_forks(rt, node_id, wt)
                if move is None:
                    continue  # the sub-hypotheses' results are in: decide again
            else:
                self._merge_forks(rt, node_id, wt)
            await self._finish(rt, node_id, outcome, why)
            return False

    async def _finish(self, rt: Runtime, node_id: int, outcome: dict, why: str) -> None:
        """Apply the current trial's verdict: confirm and merge a supported result, otherwise close or park."""
        pid = rt.project_id
        node = self.store.node(node_id)
        result, problem, flagged = outcome["result"], outcome["problem"], outcome["flagged"]
        if problem:
            self._phase(rt, node_id, Phase.DONE, status=Status.CLOSED, reason=problem)
            self.emit(pid, node_id, "closed", f"{node.label} closed: {problem}")
            return
        if flagged:
            status, reason = Status.CLOSED, f"{result.verdict}, but the check is flawed: {flagged}"
        elif result.verdict == Verdict.SUPPORTED:
            confirm = self._needs_confirmation(node, self._prereg(node_id))
            top = self._fork_parent(node) is None
            status, reason = Status.AWAITING_MERGE, (
                ("supported; waiting to replicate on the current main" if top else
                 "supported; confirming it on fresh data") + f" ({confirm})" if confirm else
                "supported; waiting to merge into the current main" if top else "supported; recording it")
        elif result.verdict == Verdict.REFUTED:
            status, reason = Status.CLOSED, f"refuted: {result.reason}"
        else:
            status, reason = Status.PARKED, f"inconclusive after {len(outcome['seeds'])} seeds: {result.reason}"
            if len(outcome["seeds"]) == 1:
                status, reason = Status.CLOSED, f"inconclusive: {result.reason}"
        self._phase(rt, node_id, Phase.DONE, status=status, reason=reason)
        if status != Status.AWAITING_MERGE:
            return
        if self._fork_parent(node) is None:
            self.store.enqueue_merge(pid, "replicate", node_id=node_id, reason=reason)
        else:
            await self._replicate(rt, self.store.node(node_id))  # off main: no need to wait for the merge queue

    def _send_back(self, rt: Runtime, node: Node, problem: str, *, start: str, baseline: str) -> Node:
        """A supported hypothesis whose confirmation runs broke goes back to an agent as a repair: a new hypothesis
        with the same claim, starting from the code that broke, with the problem in front of it."""
        pid = rt.project_id
        repair, _ = self.propose(rt, parent_id=node.id, kind=NodeKind.HYPOTHESIS, origin="repair", text=node.text,
                                 hypothesis_type=node.hypothesis_type, relevance=node.relevance,
                                 decisiveness=node.decisiveness, est_cost=node.est_cost, dedup=False,
                                 lever=node.lever, direction_id=node.direction_id)
        self.store.update_node(repair.id, start_commit=start, baseline_commit=baseline,
                               reason=f"repairing {node.label}: {problem}")
        reason = f"{problem}; sent back to an agent as {repair.label} to fix the code"
        self.store.update_node(node.id, status=Status.CLOSED, reason=reason)
        self.emit(pid, node.id, "sent_back", f"{node.label} {reason}", {"repair": repair.label})
        return self.store.node(repair.id)

    def reopen(self, pid: int, label: str) -> None:
        """Put a supported hypothesis that was closed without a verdict against it (its confirmation runs broke)
        back in line to merge. It's confirmed again only if today's rules ask for it."""
        try:
            node = self.store.node_by_label(pid, label)
        except KeyError:
            raise EngineError(f"no node {label}") from None
        if node.kind != NodeKind.HYPOTHESIS or node.status not in (Status.CLOSED, Status.PARKED):
            raise EngineError(f"{label} isn't a closed hypothesis ({node.status})")
        if node.verdict != Verdict.SUPPORTED or not node.discovery or not node.branch:
            raise EngineError(f"{label} has no supported result to merge")
        if self._fork_parent(node) is not None:
            raise EngineError(f"{label} is a sub-hypothesis; reopen its parent instead")
        reason = "reopened by you; waiting to merge into the current main"
        self.store.update_node(node.id, status=Status.AWAITING_MERGE, reason=reason, replication=None)
        self.store.enqueue_merge(pid, "replicate", node_id=node.id, reason=reason)
        self.emit(pid, node.id, "reopened", f"{label} reopened by you: it goes back in line to merge")
        self._poke()

    def _set_aside(self, rt: Runtime, node_id: int, wt: Path, why: str) -> None:
        """Close a hypothesis its agent dropped in DESIGN, before locking: nothing ran, so it isn't a test."""
        node = self.store.node(node_id)
        if rt.repo.is_dirty(wt):
            rt.repo.discard(wt)
        self.store.delete_prereg(node_id)
        self._park_forks(rt, node_id, f"its parent {node.label} was set aside")
        label = json.loads(node.novelty) if node.novelty else None
        cited = f" ({', '.join(s.get('title') or s.get('url', '') for s in label['sources'])})" \
            if label and label.get("sources") else ""
        # Before the phase change, so the graph ends the lane with this row rather than a plain "Closed".
        self.emit(rt.project_id, node_id, "set_aside", f"{node.label} set aside before testing: {why}{cited}",
                  {"trial": node.trial, "novelty": label})
        self._phase(rt, node_id, Phase.DONE, status=Status.CLOSED, reason=f"{SET_ASIDE}{why}")

    def _next_trial(self, rt: Runtime, node_id: int, wt: Path, why: str) -> None:
        """Keep the trial that just ended, and start the next one on top of the branch as it is now."""
        node = self.store.node(node_id)
        row = self.store.prereg(node_id)
        body = json.loads(row["body"]) if row else {}
        self.store.insert_trial(node_id, node.trial, claim=body.get("claim"), preregistration=row["body"] if row else None,
                                sha256=row["sha256"] if row else None, trial_start=node.trial_start,
                                prereg_commit=node.prereg_commit, treatment_commit=node.treatment_commit,
                                seeds_used=node.seeds_used, verdict=node.verdict, discovery=node.discovery,
                                analysis=node.analysis, surprise=node.surprise, outcome=why)
        self.store.delete_prereg(node_id)
        if rt.repo.is_dirty(wt):
            rt.repo.discard(wt)
            self.emit(rt.project_id, node_id, "note", f"{node.label}: uncommitted changes were discarded")
        self.store.update_node(node_id, trial=node.trial + 1, trial_start=rt.repo.rev(node.branch), prereg_commit=None,
                               treatment_commit=None, seeds_used=0, verdict=None, discovery=None, analysis=None,
                               surprise=None, novelty=None)
        self.emit(rt.project_id, node_id, "refined", f"{node.label}: trial {node.trial + 1}: {why}",
                  {"trial": node.trial + 1, "reason": why})
        self._phase(rt, node_id, Phase.DESIGN)

    async def _work_fork(self, rt: Runtime, parent_id: int, child_id: int, agent: Agent, wt: Path) -> None:
        """The parent's agent works a sub-hypothesis itself, in its own folder and session, then comes back."""
        parent, child = self.store.node(parent_id), self.store.node(child_id)
        self.store.update_node(child_id, status=Status.ACTIVE)
        self.emit(rt.project_id, child_id, "staffed", f"{child.label} staffed by {parent.label}'s agent: {child.text}",
                  {"by": parent.label})
        try:
            await self._work_hypothesis(rt, child_id, agent=agent, shared=wt)
        except (AgentFailed, AgentPaused) as e:
            if self.store.node(child_id).status == Status.ACTIVE:
                self.store.update_node(child_id, status=Status.PARKED, reason=f"stopped with {parent.label}: {e}")
            raise
        finally:
            self._count_test(child_id)
            if rt.repo.is_dirty(wt):
                rt.repo.discard(wt)
            rt.repo.switch(wt, parent.branch)
        self._merge_forks(rt, parent_id, wt)

    def _open_forks(self, node_id: int) -> list[Node]:
        node = self.store.node(node_id)
        return [c for c in self.store.nodes(node.project_id, kind=NodeKind.HYPOTHESIS)
                if c.parent_id == node_id and c.origin == "fork" and c.status in (Status.QUEUED, Status.ACTIVE)]

    async def _wait_forks(self, rt: Runtime, node_id: int) -> None:
        """Wait for the sub-hypotheses other agents are working. This agent doesn't count against the budget
        meanwhile, so one of them can take its place."""
        node = self.store.node(node_id)
        labels = ", ".join(c.label for c in self._open_forks(node_id))
        self.emit(rt.project_id, node_id, "waiting", f"{node.label}: waiting for {labels}")
        self._waiting.add(node_id)
        self._poke()
        try:
            while self._open_forks(node_id):
                if self._paused is not None:
                    raise AgentPaused(self._paused)
                async with self._settled:
                    await self._settled.wait()
        finally:
            self._waiting.discard(node_id)

    def _merge_forks(self, rt: Runtime, node_id: int, wt: Path) -> None:
        """Merge every confirmed sub-hypothesis into this branch. Its finding stands either way; code that
        conflicts with this branch stays on its own branch."""
        node = self.store.node(node_id)
        for c in self.store.nodes(rt.project_id, kind=NodeKind.HYPOTHESIS):
            if c.parent_id != node_id or c.origin != "fork" or c.status != Status.AWAITING_MERGE:
                continue
            finding = self.store.finding_for_node(c.id)
            name = finding.label if finding else c.label
            try:
                rt.repo.merge_into(wt, c.branch, f"Merge {c.label} into {node.label}: {finding.claim if finding else c.text}")
            except MergeConflict:
                reason = f"confirmed as {name}; its code conflicts with {node.label}, so it stays on its own branch"
                self.store.update_node(c.id, status=Status.MERGED, reason=reason)
                self.emit(rt.project_id, node_id, "fork_conflict", f"{node.label}: {c.label}'s code conflicts with this "
                                                                   f"branch; {name} stands, its code stays off it",
                          {"child": c.label, "finding": name})
                continue
            self.store.update_node(c.id, status=Status.MERGED, reason=f"confirmed as {name}; merged into {node.label}")
            self.emit(rt.project_id, node_id, "fork_merged", f"{node.label} merged {c.label} ({name})",
                      {"child": c.label, "finding": name})

    def _park_forks(self, rt: Runtime, node_id: int, why: str) -> None:
        for c in self.store.nodes(rt.project_id, kind=NodeKind.HYPOTHESIS, status=Status.QUEUED):
            if c.parent_id == node_id and c.origin == "fork":
                self.store.update_node(c.id, status=Status.PARKED, reason=why)


    def _check_frozen(self, rt: Runtime, node_id: int, wt: Path) -> str | None:
        """Why this branch can't run, or None. Only committed code runs."""
        node = self.store.node(node_id)
        if node.prereg_commit is None:
            return "design ended without a locked pre-registration"
        head = rt.repo.rev(node.branch)
        commits = rt.repo.commits_between(node.trial_start or node.baseline_commit, head)
        if not commits or commits[0] != node.prereg_commit:
            return "the pre-registration is not the first commit of the trial"
        prereg = self._prereg(node_id)
        if head == node.prereg_commit and not prereg.sweep and prereg.kind == "improvement":
            return "no change was committed after the pre-registration"
        if rt.repo.changed_paths(node.prereg_commit, head, PROTECTED_DIR):
            return f"commits after the pre-registration modified {PROTECTED_DIR}"
        body = rt.repo.show_file(node.prereg_commit, prereg_path(node.label, node.trial))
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
            spec = JobSpec(commit, tuple(mine), splits, heldout_dir=str(rt.heldout) if rt.heldout.is_dir() else None,
                           heldout_allowed=rt.contract.holdout in splits, cache_dir=str(rt.root / "cache"),
                           project=rt.name)
            try:
                for o in await self.backend.run(rt.repo, spec):
                    self.store.record_run(commit, o.seed, splits, o.ok, o.metrics, o.error, o.log_path)
            finally:
                for s in mine:
                    fut = self._inflight.pop((commit, s, splits))
                    if not fut.done():
                        fut.set_result(None)
        if theirs:
            await asyncio.gather(*theirs)

    async def _compare(self, rt: Runtime, treatment: str, baseline: str, seeds: list[int], prereg: Preregistration,
                       split: str = "val", look: verdicts.Look | None = None
                       ) -> tuple[verdicts.VerdictResult | None, str | None]:
        await asyncio.gather(self._measure(rt, treatment, seeds, (split,)), self._measure(rt, baseline, seeds, (split,)))
        kind = prereg.kind
        vals, failed = self.store.values(treatment, seeds, split)
        base_vals, base_failed = self.store.values(baseline, seeds, split)
        if base_failed and kind == "improvement":  # main itself failing is the platform's problem, not the idea's
            seed, err = next(iter(base_failed.items()))
            raise EngineError(f"baseline {baseline[:8]} failed on {len(base_failed)} seeds (seed {seed}: {err})")
        must_fail = kind == "computation" and "must_fail" in (prereg.check or {})
        exact = prereg.deterministic
        for arm, broken in (("the changed code" if kind == "improvement" else
                             "the treatment condition" if kind == "comparison" else "the check", failed),
                            ("the control condition" if kind == "comparison" else "the must-fail condition",
                             base_failed if kind == "comparison" or must_fail else {})):
            if broken:
                seed, err = next(iter(broken.items()))
                return None, f"{arm} failed on {len(broken)} of {len(seeds)} seeds (seed {seed}: {err})"
        try:
            if kind == "comparison":
                return verdicts.evaluate_comparison(rt.contract, prereg.metric, prereg.check["better"],
                                                    prereg.min_effect, vals, base_vals, look=look,
                                                    deterministic=exact), None
            if kind == "computation":
                return verdicts.evaluate_computation(rt.contract, prereg.metric, vals,
                                                     must_fail=base_vals if must_fail else None, look=look,
                                                     deterministic=exact), None
            return verdicts.evaluate(rt.contract, prereg.metric, prereg.min_effect, vals, base_vals, look=look,
                                     deterministic=exact), None
        except (KeyError, ValueError) as e:  # a metric missing, or not finite (training diverged)
            return None, str(e.args[0])

    async def _prove(self, rt: Runtime, commit: str, prereg: Preregistration
                     ) -> tuple[verdicts.VerdictResult | None, str | None]:
        """A proof check: Lean compiles the committed file, and the theorem must prove the locked statement.

        A proof Lean rejects doesn't make the claim false, so the verdict is inconclusive, never refuted; Lean's
        messages go into the reason, for the agent's next trial.
        """
        check = prereg.check or {}
        try:
            source = rt.repo.show_file(commit, check["file"])
        except GitError:
            source = None
        if source is None:
            result = None
            ok, reason = False, f"{check['file']} isn't in the committed code"
        else:
            try:
                result = await self.lean.check(source, name=check["file"], theorem=check["theorem"],
                                               statement=check["statement"], opens=tuple(check.get("opens") or ()))
            except LeanUnavailable as e:
                return None, str(e)
            ok, reason = result.ok, result.summary
            if not ok and result.errors:
                reason += ":\n" + "\n".join(result.errors)[:3000]
        cmp = verdicts.Comparison(metric="proved", direction="max", n_treatment=1, n_baseline=0,
                                  mean_treatment=float(ok), mean_baseline=0.0, effect=float(ok), se=0.0,
                                  df=float("inf"), p_value=0.0 if ok else 1.0, ci_level=rt.contract.ci_level,
                                  ci_low=float(ok), ci_high=float(ok))
        verdict = verdicts.Verdict.SUPPORTED if ok else verdicts.Verdict.INCONCLUSIVE
        reason = (f"Lean accepted the proof: {reason}" if ok else f"Lean didn't accept the proof: {reason}")
        return verdicts.VerdictResult(verdict, reason, 0.0, rt.contract.alpha, cmp, ()), None

    def _seeds(self, rt: Runtime, start: int, k: int, fresh: bool) -> list[int]:
        return self.store.allocate_fresh_seeds(rt.project_id, k) if fresh else list(range(start, start + k))

    async def _decide(self, rt: Runtime, node: Node, treatment: str, baseline: str, prereg: Preregistration,
                      *, fresh: bool, split: str = "val") -> tuple[verdicts.VerdictResult | None, str | None, list[int]]:
        """Run the pre-registered test and compute its verdict.

        Deterministic code runs once, on seed 0, and the criterion is checked on that output. A statistical test
        runs up to the agent's n seeds in sequential looks and stops at the first look that settles it (see
        ``verdicts.looks``); if the last look is still inconclusive, so is the test. Discovery uses seeds 0, 1,
        2, ...; confirmations and Doubt retests use seeds never used before in the project.
        """
        if prereg.kind == "proof":
            result, problem = await self._prove(rt, treatment, prereg)
            return result, problem, []
        if prereg.deterministic:
            seeds = [0]
            result, problem = await self._compare(rt, treatment, baseline, seeds, prereg, split)
            return result, problem, seeds
        c, pid = rt.contract, rt.project_id
        plan = verdicts.looks(prereg.seeds, c.alpha, c.ci_level)
        seeds: list[int] = []
        result, problem = None, None
        for look in plan:
            seeds += self._seeds(rt, len(seeds), look.n - len(seeds), fresh)
            result, problem = await self._compare(rt, treatment, baseline, seeds, prereg, split, look)
            if result is None:
                break
            if look.count > 1:
                result = replace(result, reason=result.reason + look.text())
            if result.verdict != Verdict.INCONCLUSIVE or look.final:
                break
            nxt = plan[look.index]
            self.emit(pid, node.id, "more_seeds", f"{node.label}: not settled at {look.n} seeds ({result.reason}); "
                                                  f"running to {nxt.n} of {prereg.seeds}")
        return result, problem, seeds

    def _arms(self, rt: Runtime, node: Node, head: str, prereg: Preregistration) -> tuple[str, str] | str:
        """The commits a check runs: (treatment, control) for a comparison, (condition, must-fail) for a computation.

        Each condition is written into the check's JSON config on top of ``head`` as its own commit, so runs are
        cached and every condition is exactly reproducible. The config's settings come from the hypothesis's own
        commit, not from ``head``: on main, another hypothesis may since have changed the same file. Each arm also
        names its config in the run pointer, so the code runs exactly that config. Returns why it can't be built,
        instead, on failure.
        """
        spec = prereg.check
        if spec["kind"] == "computation" and "config" not in spec:
            return head, head  # registered before computations had to name a config
        source = node.treatment_commit or head
        try:
            original = json.loads(rt.repo.show_file(source, spec["config"]))
        except (GitError, ValueError) as e:
            return f"the check's config {spec['config']} can't be read as JSON: {e}"
        if spec["kind"] == "comparison":
            conditions = [("treatment", spec["treatment"]), ("control", spec["control"])]
        else:
            conditions = [("condition", spec.get("condition", {}))]
            if "must_fail" in spec:
                conditions.append(("must-fail", spec["must_fail"]))
        texts, messages = [], []
        for which, overrides in conditions:
            cfg = copy.deepcopy(original)
            for key, value in overrides.items():
                if not _set_path(cfg, key, value):
                    return f"the {which} condition sets {key!r}, which {spec['config']} doesn't have"
            texts.append(json.dumps(cfg, indent=2) + "\n")
            messages.append(f"{node.label} {which}: " + ", ".join(f"{k}={json.dumps(v)}" for k, v in overrides.items()))
        commits = rt.repo.commit_variants(head, spec["config"], texts, messages,
                                          scratch=rt.scratch / f"arms-{node.label}-{head[:8]}",
                                          ref_prefix=f"refs/autoresearch/arms/{node.label}/{head[:12]}",
                                          extra={RUN_POINTER: json.dumps({"config": spec["config"]}) + "\n"})
        return (commits[0], commits[1]) if len(commits) == 2 else (commits[0], commits[0])

    def _merges_code(self, rt: Runtime, prereg: Preregistration) -> bool:
        """Whether a replicated finding's code joins main. Improvements always do. In a project with no target,
        every finding does: main holds the shared code and the findings, so later work builds on both."""
        if not rt.contract.has_target:
            return True
        return prereg.type == HypothesisType.IMPROVEMENT and prereg.kind == "improvement"

    def _must_apply_to_main(self, rt: Runtime, prereg: Preregistration) -> bool:
        """Whether a supported result only counts once its code merges into main: an improvement on a target
        metric does, since the claim is that main gets better. Every other claim stands on the code it was
        tested with."""
        return rt.contract.has_target and prereg.type == HypothesisType.IMPROVEMENT and prereg.kind == "improvement"

    def _replication_split(self, rt: Runtime, prereg: Preregistration) -> str:
        """Open-ended projects replicate on held-back data or models; optimization projects on fresh seeds."""
        return rt.contract.holdout if not rt.contract.has_target else "val"

    @staticmethod
    def _needs_confirmation(node: Node, prereg: Preregistration) -> str:
        """Why a supported result has to hold up on fresh data before it counts, or "" when it needn't.

        A first pre-registered test counts on its own. A statistical result that came out of exploration is
        flattered by it, so it's repeated: the best of a sweep, or a claim refined over earlier trials. A
        deterministic result is exact, so it never is.
        """
        if prereg.deterministic:
            return ""
        if prereg.sweep:
            return f"it was the best of {len(prereg.sweep['conditions'])} settings"
        if node.trial > 1:
            return f"it came after {node.trial - 1} earlier trial{'s' if node.trial > 2 else ''}"
        return ""

    async def _sweep(self, rt: Runtime, node: Node, head: str, base: str,
                     prereg: Preregistration) -> tuple[str | None, dict | None, str | None]:
        """Run every pre-registered setting on the discovery seeds and pick the best on validation.

        Each setting becomes its own commit on top of the agent's code, so runs are cached and the
        winner can be merged like any change. Picking the best of many flatters it; the verdict and
        then replication on fresh seeds are what keep that honest.
        """
        spec = prereg.sweep
        try:
            original = json.loads(rt.repo.show_file(head, spec["file"]))
        except (GitError, ValueError) as e:
            return None, None, f"the sweep's config {spec['file']} can't be read as JSON: {e}"
        texts, messages, labels = [], [], []
        n = len(spec["conditions"])
        for i, condition in enumerate(spec["conditions"], 1):
            cfg = copy.deepcopy(original)
            for key, value in condition.items():
                if not _set_path(cfg, key, value):
                    return None, None, f"sweep setting {i} sets {key!r}, which {spec['file']} doesn't have"
            label = ", ".join(f"{k}={json.dumps(v)}" for k, v in condition.items())
            texts.append(json.dumps(cfg, indent=2) + "\n")
            messages.append(f"{node.label} sweep {i}/{n}: {label}")
            labels.append(label)
        commits = rt.repo.commit_variants(head, spec["file"], texts, messages, scratch=rt.scratch / f"sweep-{node.label}",
                                          ref_prefix=f"refs/autoresearch/sweeps/{node.label}")
        seeds = [0] if prereg.deterministic else list(range(prereg.seeds))
        await asyncio.gather(self._measure(rt, base, seeds, ("val",)),
                             *(self._measure(rt, c, seeds, ("val",)) for c in dict.fromkeys(commits)))
        rows = []
        for condition, label, commit in zip(spec["conditions"], labels, commits):
            result, problem = await self._compare(rt, commit, base, seeds, prereg)
            row = {"condition": condition, "label": label, "commit": commit, "ok": result is not None}
            if result is None:
                row["problem"] = problem
            else:
                row.update(effect=result.primary.effect, p_value=result.primary.p_value, verdict=str(result.verdict),
                           guardrails_ok=all(c.ok for c in result.guardrails))
            rows.append(row)
        record = {"file": spec["file"], "seeds": seeds, "conditions": rows}
        ran = [r for r in rows if r["ok"]]
        if not ran:
            return None, record, f"every sweep setting failed to run ({rows[0]['problem']})"
        best = max([r for r in ran if r["guardrails_ok"]] or ran, key=lambda r: r["effect"])
        record["chosen"] = rows.index(best)
        return best["commit"], record, None

    def _check_prediction(self, rt: Runtime, prereg: Preregistration, treatment: str, baseline: str,
                          seeds: list[int]) -> dict | None:
        """Compare each metric's change with the pre-registered range. None when there was no numeric prediction.

        A metric is a surprise when its whole confidence interval lies outside the predicted range.
        """
        if not prereg.expected:
            return None
        vals, _ = self.store.values(treatment, seeds, "val")
        base_vals, _ = self.store.values(baseline, seeds, "val")
        metrics = []
        names = ([m.name for m in rt.contract.metrics if m.name in prereg.expected]  # primary metric first
                 if prereg.kind == "improvement" else list(prereg.expected))
        for name in names:
            low, high = prereg.expected[name]
            entry: dict = {"metric": name, "expected": [low, high]}
            if name == "pass_rate" and prereg.kind == "computation":
                runs = vals.get(prereg.metric)
                if runs:
                    rate = fmean(runs)
                    entry.update(observed=rate, ci=[rate, rate], outside=rate < low or rate > high)
                else:
                    entry.update(observed=None, ci=None, outside=True, note=f"{prereg.metric} was not reported")
                metrics.append(entry)
                continue
            test = verdicts.paired if prereg.kind == "comparison" else verdicts.welch
            try:
                if prereg.deterministic:
                    cmp = verdicts.exact(vals[name], base_vals[name], metric=name, direction="max")
                else:
                    cmp = test(vals[name], base_vals[name], metric=name, direction="max",
                               ci_level=rt.contract.ci_level)  # "max": effect = treatment - baseline
                entry.update(observed=cmp.effect, ci=[cmp.ci_low, cmp.ci_high],
                             outside=cmp.ci_high < low or cmp.ci_low > high)
            except (KeyError, ValueError) as e:
                entry.update(observed=None, ci=None, outside=True, note=str(e.args[0]) if e.args else "not reported")
            metrics.append(entry)
        return {"metrics": metrics, "surprising": any(m["outside"] for m in metrics)}

    async def _confirm_surprise(self, rt: Runtime, node: Node, prereg: Preregistration, treatment: str, base: str,
                                prediction: dict, k: int) -> dict:
        """Repeat a surprising result on fresh seeds. It counts as a surprise only if the same metric lands outside
        its predicted range on the same side again: noise and broken code produce one-off surprises. Costs compute,
        not agent tokens. Deterministic code would give the same output again, so its surprise stands as it is."""
        if prereg.deterministic:
            matched = [m["metric"] for m in prediction["metrics"] if m["outside"] and _side(m) != "missing"]
            return {"seeds": [], "metrics": prediction["metrics"], "confirmed": bool(matched), "matched": matched}
        seeds = self.store.allocate_fresh_seeds(rt.project_id, k)
        self.emit(rt.project_id, node.id, "confirming",
                  f"{node.label}: the result fell outside the predicted range; repeating it on {k} fresh seeds")
        await asyncio.gather(self._measure(rt, treatment, seeds, ("val",)), self._measure(rt, base, seeds, ("val",)))
        again = self._check_prediction(rt, prereg, treatment, base, seeds) or {"metrics": []}
        first = {m["metric"]: _side(m) for m in prediction["metrics"] if m["outside"]}
        repeat = {m["metric"]: _side(m) for m in again["metrics"] if m["outside"]}
        matched = [name for name, side in first.items() if side != "missing" and repeat.get(name) == side]
        verdict = "confirmed" if matched else "not confirmed"
        self.emit(rt.project_id, node.id, "surprise_checked",
                  f"{node.label}: surprise {verdict} on fresh seeds" + (f" ({', '.join(matched)})" if matched else ""))
        return {"seeds": seeds, "metrics": again["metrics"], "confirmed": bool(matched), "matched": matched}

    @staticmethod
    def _expected_analysis(result: verdicts.VerdictResult, prediction: dict, sweep: dict | None) -> str:
        parts = []
        if sweep:
            best = sweep["conditions"][sweep["chosen"]]
            parts.append(f"Best of {len(sweep['conditions'])} settings: {best['label']}.")
        changes = "; ".join(f"{m['metric']} changed by {m['observed']:+.4g} (predicted {m['expected'][0]:+.4g} "
                            f"to {m['expected'][1]:+.4g})" if m.get("observed") is not None else
                            f"{m['metric']} was not reported" for m in prediction["metrics"])
        if prediction.get("surprising"):
            k = len(prediction["confirmation"]["seeds"])
            parts.append(f"The first run fell outside the prediction ({changes}), but a repeat on {k} fresh seeds "
                         f"didn't, so it was treated as noise.")
            parts.append(f"Verdict: {result.verdict} ({result.reason}). No agent analysis was needed.")
            return " ".join(parts)
        parts.append(f"As predicted: {changes}.")
        parts.append(f"Verdict: {result.verdict} ({result.reason}). No agent analysis was needed.")
        return " ".join(parts)

    # -------------------------------------------------------------- merge queue

    async def _merge_item(self, rt: Runtime, item) -> None:
        if item["kind"] == "replicate":
            await self._replicate(rt, self.store.node(item["node_id"]))
        elif item["kind"] == "doubt":
            await self._doubt(rt, self.store.finding(item["finding_id"]), item["reason"] or "Doubt")
        else:
            raise EngineError(f"unknown merge queue item {item['kind']!r}")

    async def _replicate(self, rt: Runtime, node: Node) -> None:
        """Confirm a concluded hypothesis on fresh data, then merge it. A top-level hypothesis replicates on top
        of the current main (through the merge queue). A sub-hypothesis is confirmed on its own branch against
        the code it forked from, and then waits for its parent to merge it."""
        pid = rt.project_id
        prereg = self._prereg(node.id)
        version = self.store.current_version(pid)
        main = rt.repo.rev("main")
        parent = self._fork_parent(node)
        if parent is not None:
            candidate = None
        else:
            try:
                candidate = rt.repo.merge_scratch(
                    main, node.branch, message=f"Merge {node.label}: {prereg.claim}",
                    scratch=rt.scratch / f"merge-{node.label}", keep_ref=f"refs/autoresearch/candidates/{node.label}",
                )
            except MergeConflict:
                candidate = None
        if candidate is None and parent is None and self._must_apply_to_main(rt, prereg):
            # An improvement that no longer applies to main. Test it again from scratch on the current main.
            retry, _ = self.propose(rt, parent_id=node.id, kind=NodeKind.HYPOTHESIS, origin="rebase", text=node.text,
                                    hypothesis_type=node.hypothesis_type, relevance=node.relevance,
                                    decisiveness=node.decisiveness, est_cost=node.est_cost, dedup=False,
                                    lever=node.lever, direction_id=node.direction_id)  # same idea, same records
            reason = f"conflicts with main at v{version}; re-queued on the current main as {retry.label}"
            self.store.update_node(node.id, status=Status.CLOSED, reason=reason)
            self.emit(pid, node.id, "conflict", f"{node.label} {reason}")
            return
        # Any other claim stands on the code it was tested with. If that code conflicts with main, it replicates
        # on its own branch and stays off main: testing it again from scratch would spend agents to learn nothing.
        off_main = candidate is None
        head = rt.repo.rev(node.branch) if off_main else candidate
        if off_main and parent is None:
            self.emit(pid, node.id, "off_main", f"{node.label}'s code conflicts with main at v{version}; it stands "
                                                f"on its own branch, and its code stays off main")

        # Confirm on fresh data only a result exploration may have flattered. An improvement that has to apply
        # to main is measured again (on the discovery seeds, by the same rule) only if main moved since it was
        # tested; anything else stands on its discovery result.
        confirm = self._needs_confirmation(node, prereg)
        moved = (not off_main and parent is None and self._must_apply_to_main(rt, prereg)
                 and main != node.baseline_commit)
        split = self._replication_split(rt, prereg) if confirm else "val"
        where = "held-back data" if split != "val" else "fresh seeds"
        on = "its own branch" if off_main else f"v{version}"
        discovery = json.loads(node.discovery)
        arms, seeds, result = None, [], None
        if confirm or moved:
            judged, against = head, (node.baseline_commit if off_main else main)
            if prereg.kind != "improvement":
                made = self._arms(rt, node, head, prereg)
                if isinstance(made, str):
                    self.store.update_node(node.id, status=Status.CLOSED, reason=f"can't replicate on v{version}: {made}")
                    self.emit(pid, node.id, "closed", f"{node.label} closed: can't replicate on v{version}: {made}")
                    return
                judged, against = made
                arms = {"treatment": made[0], "control": made[1]}
            if confirm:
                self.emit(pid, node.id, "replicating", f"{node.label}: replicating on {on} with {where} ({confirm})")
            else:
                self.emit(pid, node.id, "rechecking", f"{node.label}: main moved since it was tested; measuring it "
                                                      f"again on v{version}")
            result, problem, seeds = await self._decide(rt, node, judged, against, prereg, fresh=bool(confirm),
                                                        split=split)
            what = "replication" if confirm else "recheck"
            if result is None and parent is not None:  # a sub-hypothesis: its parent's agent decides what's next
                self.store.update_node(node.id, status=Status.CLOSED, reason=f"{what} runs failed: {problem}")
                self.emit(pid, node.id, "closed", f"{node.label} closed: {what} runs failed: {problem}")
                return
            if result is None:
                # The runs broke (a hang, a crash), which says nothing about the claim: send the code back to an
                # agent to fix, instead of closing the hypothesis as if the claim had failed.
                self._send_back(rt, node, f"{what} runs failed: {problem}", start=head,
                                baseline=node.baseline_commit if off_main else main)
                return
            self.store.update_node(node.id, replication=json.dumps(result.to_dict()
                                                                   | {"purpose": "confirmation" if confirm else "recheck"}))
            if result.verdict != Verdict.SUPPORTED:
                reason = (f"failed replication on {on}" if confirm else f"no longer holds on v{version}") + \
                    f" ({result.verdict}: {result.reason})"
                self.store.update_node(node.id, status=Status.CLOSED, reason=reason)
                self.emit(pid, node.id, "replication_failed", f"{node.label} {reason}", result.to_dict())
                return
        measured = result.to_dict() if result else discovery
        # How the finding earned its place, for the reasons below.
        if confirm:
            how = f"replicated on {on}" + (" with held-back data" if split != "val" else "")
        elif moved:
            how = f"rechecked on v{version}"
        else:
            how = "deterministic" if prereg.deterministic else "first pre-registered trial"

        provenance = {
            "hypothesis": node.label, "branch": node.branch, "preregistration_sha256": self.store.prereg(node.id)["sha256"],
            "prereg_commit": node.prereg_commit, "treatment_commit": node.treatment_commit,
            "discovery_baseline_commit": node.baseline_commit, "discovery": discovery, "discovery_seeds": node.seeds_used,
            "evidence": prereg.evidence or "statistical", "confirmation": confirm or None,
            "replication_main_commit": main, "candidate_commit": candidate,
            "replication": result.to_dict() if result else None,
            "replication_seeds": seeds if result else None, "replication_split": split if confirm else None,
            "off_main": off_main, "trials": node.trial, **({"parent": parent.label} if parent else {}),
            **({"check": prereg.check, "replication_arms": arms} if arms else {}),
        }
        cmp = measured["primary"]
        common = dict(project_id=pid, node_id=node.id, type=prereg.type, claim=prereg.claim, metric=prereg.metric,
                      effect=cmp["effect"], ci_low=cmp["ci_low"], ci_high=cmp["ci_high"], p_value=cmp["p_value"],
                      n_seeds=cmp["n_treatment"], measured_on_version=version, status=str(FindingStatus.ESTABLISHED),
                      provenance=json.dumps(provenance))
        withdrawn = self._withdraw_invalidated(rt, node, prereg)
        if self._merges_code(rt, prereg) and not off_main and parent is None:
            rt.repo.fast_forward_main(candidate)
            new_version = version + 1
            rt.repo.tag(f"baseline/v{new_version}", candidate)
            finding = self.store.insert_finding(merge_commit=candidate, **common)
            self.store.add_version(pid, new_version, candidate, finding.id, f"{finding.label}: {prereg.claim}")
            reason = f"{how}; merged as {finding.label}; main is now v{new_version}"
            self.store.update_node(node.id, status=Status.MERGED, reason=reason + withdrawn)
            self.emit(pid, node.id, "merged", f"{node.label} {reason}{withdrawn}", {"finding": finding.label})
            await self._evaluate_version(rt, new_version)
        elif parent is not None:
            finding = self.store.insert_finding(merge_commit=None, **common)
            rt.repo.tag(f"finding/{finding.label}", head)
            reason = (f"confirmed on {where}" if confirm else how) + \
                f"; recorded as {finding.label}; waiting to merge into {parent.label}"
            self.store.update_node(node.id, status=Status.AWAITING_MERGE, reason=reason + withdrawn)
            self.emit(pid, node.id, "established", f"{node.label} {reason}{withdrawn}",
                      {"finding": finding.label, "parent": parent.label})
            self._label_finding(rt, node, finding)
            return  # the map is redrawn when the top-level hypothesis lands, not for each step inside it
        else:
            finding = self.store.insert_finding(merge_commit=None, **common)
            rt.repo.tag(f"finding/{finding.label}", head if off_main else node.treatment_commit)
            reason = (f"{how}; recorded as {finding.label} (its code conflicts with main, so it stays off main)"
                      if off_main else f"{how}; recorded as {finding.label}")
            self.store.update_node(node.id, status=Status.MERGED, reason=reason + withdrawn)
            self.emit(pid, node.id, "established", f"{node.label} {reason}{withdrawn}", {"finding": finding.label})
        self._queue_redraw(rt, f"after {finding.label}")
        self._label_finding(rt, node, finding)

    def _withdraw_invalidated(self, rt: Runtime, node: Node, prereg: Preregistration) -> str:
        """Withdraw the findings a newly established one was pre-registered to show wrong. Returns a note."""
        done = []
        for label in prereg.invalidates:
            try:
                target = self.store.finding_by_label(rt.project_id, label)
            except KeyError:
                continue
            if target.status != FindingStatus.ESTABLISHED:
                continue
            why = f"withdrawn: {node.label} showed it wrong ({prereg.claim})"
            self.store.update_finding(target.id, status=str(FindingStatus.WITHDRAWN))
            self.store.record_doubt(target.id, f"{node.label}: {prereg.claim}", "withdrawn",
                                    {"by": node.label, "version": self.store.current_version(rt.project_id)})
            self.store.update_node(target.node_id, status=Status.REVERTED, reason=why)
            self.emit(rt.project_id, target.node_id, "withdrawn", f"{label} {why}")
            done.append(label)
        return f"; withdrew {', '.join(done)}" if done else ""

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
        split = self._replication_split(rt, prereg)
        try:
            if prereg.kind != "improvement":
                # Re-run the check on current main (with the finding's code, if it isn't merged there). Code that
                # conflicts with main is retested on its own branch, as it was established.
                if finding.merge_commit:
                    tree = main
                else:
                    try:
                        tree = rt.repo.merge_scratch(main, node.branch, message=f"Doubt {n}: {finding.label} on v{version}",
                                                     scratch=scratch, keep_ref=ref)
                    except MergeConflict:
                        tree = rt.repo.rev(node.branch)
                made = self._arms(rt, node, tree, prereg)
                if isinstance(made, str):
                    raise MergeConflict(made)
                treatment, baseline = made
            elif finding.type == HypothesisType.IMPROVEMENT:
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

        how = "running it again" if prereg.deterministic else "with fresh seeds"
        self.emit(pid, node.id, "doubting", f"{finding.label}: retesting on v{version} {how} ({reason})")
        result, problem, seeds = await self._decide(rt, node, treatment, baseline, prereg, fresh=True, split=split)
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
        if finding.type != HypothesisType.IMPROVEMENT or prereg.kind != "improvement":
            return  # its code, if merged, stays: later work may build on it; the finding itself is withdrawn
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
        if not rt.contract.has_target:
            return  # no target metric to score versions on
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
        if not rt.contract.has_target:
            return
        for row in self.store.versions(rt.project_id):
            if row["val"] is None:
                await self._evaluate_version(rt, row["version"])


def _side(m: dict) -> str:
    """Where a metric landed against its predicted range: above, below, or missing (not reported)."""
    if m.get("observed") is None:
        return "missing"
    return "above" if m["ci"][0] > m["expected"][1] else "below"


def _set_path(cfg: dict, key: str, value) -> bool:
    """Set an existing config key; dots reach into nested objects ("optimizer.lr"). False if it doesn't exist."""
    if isinstance(cfg, dict) and key in cfg:
        cfg[key] = value
        return True
    head, _, rest = key.partition(".")
    if rest and isinstance(cfg, dict) and isinstance(cfg.get(head), dict):
        return _set_path(cfg[head], rest, value)
    return False
