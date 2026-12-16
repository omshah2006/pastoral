"""JSON views of a project for the Mac app.

``project_state`` is everything the main window draws: the research graph as
git-style rows, the queue, findings, baseline versions, budget and Claude
usage. ``node_detail`` and ``transcript`` back the inspector.

The graph follows the design's git mapping. ``main`` is established
knowledge; each hypothesis is a lane that forks from main where it was
staffed (or from the row where its surprise was noticed) and ends when it is
merged, closed or parked. Rows are in chronological order; the app lays out
the lanes.

Test-split numbers appear only on baseline versions, as the engine records
them.
"""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from . import scheduler
from .contract import Contract
from .db import Store
from .gitrepo import GitError, Repo
from .models import FindingStatus, Node, NodeKind, Status
from .prereg import PROTECTED_DIR

NOTICE_KINDS = ("paused", "held", "saturated", "idle", "error")  # "budget" notices came from the old lifetime budget
BRANCH_KINDS = {"preregistered", "commit", "sweep", "verdict", "surprise", "phase", "replicating", "replication_failed",
                "conflict", "closed", "agent_failed", "merged", "established"}  # drawn on a hypothesis lane
DIFF_LIMIT = 60_000
TRANSCRIPT_TEXT_LIMIT = 4_000


def clean(value: Any) -> Any:
    """Make a value JSON-safe: NaN and infinities become null."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    return value


def _json(text: str | None) -> Any:
    return json.loads(text) if text else None


def _result(verdict_json: str | None) -> dict | None:
    """The headline of a stored VerdictResult."""
    d = _json(verdict_json)
    if not d:
        return None
    p = d["primary"]
    return {
        "verdict": d["verdict"], "reason": d["reason"], "metric": p["metric"], "effect": p["effect"],
        "ci_low": p["ci_low"], "ci_high": p["ci_high"], "ci_level": p["ci_level"], "p_value": p["p_value"],
        "n": p["n_treatment"], "mean_treatment": p["mean_treatment"], "mean_baseline": p["mean_baseline"],
        "min_effect": d["min_effect"],
        "guardrails": [{"metric": g["metric"], "regression": g["regression"], "max_regression": g["max_regression"],
                        "ok": g["ok"], "note": g.get("note", "")} for g in d.get("guardrails", [])],
    }


def _event_data(row) -> dict:
    return json.loads(row["data"]) if row["data"] else {}


# ---------------------------------------------------------------- summaries


def contract_view(c: Contract) -> dict:
    return {
        "metrics": [{"name": m.name, "direction": m.direction, "min_effect": m.min_effect,
                     "description": m.description} for m in c.metrics],
        "guardrails": [{"metric": g.metric, "direction": g.direction, "max_regression": g.max_regression}
                       for g in c.guardrails],
        "alpha": c.alpha, "ci_level": c.ci_level, "discovery_seeds": c.discovery_seeds,
        "max_seeds": c.max_seeds, "replication_seeds": c.replication_seeds, "stale_after": c.stale_after,
    }


def usage(store: Store, pid: int) -> dict:
    """Claude Code calls so far, with Claude Code's own cost estimate at API rates."""
    calls, cost, ms, costed = 0, 0.0, 0, False
    for row in store.events(pid):
        if row["kind"] != "agent":
            continue
        d = _event_data(row)
        calls += 1
        if d.get("cost_usd") is not None:
            cost += float(d["cost_usd"])
            costed = True
        ms += int(d.get("duration_ms") or 0)
    return {"agent_calls": calls, "cost_usd": cost if costed else None, "agent_seconds": ms / 1000}


def project_summary(store: Store, pid: int, *, running: bool = False, held: bool = False) -> dict:
    row = store.project(pid)
    contract = Contract.from_json(row["contract"])
    nodes = store.nodes(pid)
    root = next((n for n in nodes if n.parent_id is None and n.kind == NodeKind.QUESTION), None)
    counts: dict[str, int] = {}
    for n in nodes:
        if n.kind == NodeKind.HYPOTHESIS:
            counts[n.status] = counts.get(n.status, 0) + 1
    notice = None
    for ev in reversed(store.events(pid)):
        if ev["kind"] in NOTICE_KINDS:
            notice = {"kind": ev["kind"], "message": ev["message"], "ts": ev["ts"]}
            break
        if ev["kind"] == "staffed":
            break  # work resumed after the last notice
    return {
        "id": pid, "name": row["name"], "agent": row["agent"], "budget": row["budget"],
        "version": store.current_version(pid), "running": running, "held": held,
        "question": root.text if root else "", "created_at": row["created_at"],
        "contract": contract_view(contract), "counts": counts,
        "findings": sum(f.status == FindingStatus.ESTABLISHED for f in store.findings(pid)),
        "active": sum(n.status == Status.ACTIVE for n in nodes),
        "notice": notice, "usage": usage(store, pid),
    }


def _ready(node: Node, by_id: dict[int, Node]) -> bool:
    """Mirror of Engine._ready: a node waits while an ancestor hypothesis is undecided."""
    parent_id = node.parent_id
    while parent_id is not None:
        parent = by_id[parent_id]
        if parent.kind == NodeKind.HYPOTHESIS and parent.status in (Status.ACTIVE, Status.AWAITING_MERGE):
            return False
        parent_id = parent.parent_id
    return True


def node_summary(n: Node, by_id: dict[int, Node]) -> dict:
    parent = by_id.get(n.parent_id) if n.parent_id else None
    return {
        "label": n.label, "kind": n.kind, "status": n.status, "phase": n.phase, "text": n.text,
        "origin": n.origin, "type": n.hypothesis_type, "parent": parent.label if parent else None,
        "reason": n.reason, "score": n.score, "rank": n.rank_override, "lever": n.lever,
        "result": _result(n.discovery), "replication": _result(n.replication),
        "created_at": n.created_at, "updated_at": n.updated_at,
    }


def queue(store: Store, pid: int) -> list[dict]:
    """Queued nodes in the order the engine will staff them, with what decides that order."""
    nodes = store.nodes(pid)
    by_id = {n.id: n for n in nodes}
    records = scheduler.lever_records(nodes)
    queued = scheduler.order([n for n in nodes if n.status == Status.QUEUED], records)
    ready = {n.id for n in queued if _ready(n, by_id)}
    hungry = scheduler.needs_ideas([n for n in queued if n.id in ready], nodes, store.project(pid)["budget"])
    items = []
    for n in queued:
        record = records.get(n.lever) if n.lever else None
        items.append(node_summary(n, by_id) | {
            "ready": n.id in ready,
            "priority": scheduler.priority(n, records),
            "lever_record": {"tested": record.tested, "supported": record.wins} if record else None,
            # a question the agents opened waits until few untested ideas are left
            "waiting_for_ideas": scheduler.waits_for_ideas(n) and not hungry,
        })
    return items


def findings(store: Store, pid: int) -> list[dict]:
    contract = Contract.from_json(store.project(pid)["contract"])
    current = store.current_version(pid)
    by_id = {n.id: n for n in store.nodes(pid)}
    out = []
    for f in store.findings(pid):
        out.append({
            "label": f.label, "node": by_id[f.node_id].label, "type": f.type, "claim": f.claim, "metric": f.metric,
            "effect": f.effect, "ci_low": f.ci_low, "ci_high": f.ci_high, "p_value": f.p_value,
            "n_seeds": f.n_seeds, "measured_on_version": f.measured_on_version, "status": f.status,
            "stale": f.status == FindingStatus.ESTABLISHED and current - f.measured_on_version >= contract.stale_after,
            "merge_commit": f.merge_commit, "provenance": _json(f.provenance), "created_at": f.created_at,
            "doubts": [{"reason": d["reason"], "verdict": d["verdict"], "result": _json(d["result"]),
                        "created_at": d["created_at"]} for d in store.doubts(f.id)],
        })
    return out


def versions(store: Store, pid: int) -> list[dict]:
    labels = {f.id: f.label for f in store.findings(pid)}
    return [{"version": v["version"], "commit": v["commit_sha"], "finding": labels.get(v["finding_id"]),
             "note": v["note"], "val": _json(v["val"]), "test": _json(v["test"]), "created_at": v["created_at"]}
            for v in store.versions(pid)]


# -------------------------------------------------------------------- graph


def timeline(store: Store, pid: int) -> list[dict]:
    """The research graph as git-style rows, oldest first.

    Each row has a ``lane`` ("main" or a hypothesis label). The first row of a
    hypothesis lane carries ``fork`` (the id of the row it branches from); its
    last row carries ``ends``, or a main row lists it in ``joins`` when it is
    merged.
    """
    nodes = store.nodes(pid)
    by_id = {n.id: n for n in nodes}
    by_label = {n.label: n for n in nodes}
    finding_versions = {v["finding"]: v["version"] for v in versions(store, pid) if v["finding"]}

    rows: list[dict] = []
    version_row: dict[int, dict] = {}
    surprise_row: dict[str, int] = {}  # child label -> row id where it was noticed
    lane_start: dict[str, dict] = {}  # hypothesis label -> its first row
    last_verdict: dict[str, str] = {}
    open_lanes: set[str] = set()
    current_version = 0

    def add(ev, lane: str, kind: str, title: str, *, node: str | None = None, detail: str | None = None,
            tone: str = "neutral", **extra) -> dict:
        row = {"id": ev["id"], "ts": ev["ts"], "lane": lane, "kind": kind, "node": node, "title": title,
               "detail": detail, "tone": tone, "fork": None, "ends": False, "joins": [], "version": None}
        row.update(extra)
        rows.append(row)
        return row

    def end_lane(label: str) -> None:
        open_lanes.discard(label)

    def without_label(message: str, label: str) -> str:
        return message[len(label):].lstrip(" :") if message.startswith(label) else message

    for ev in store.events(pid):
        kind, data = ev["kind"], _event_data(ev)
        node = by_id.get(ev["node_id"]) if ev["node_id"] else None
        label = node.label if node else None

        if kind == "project":
            version_row[0] = add(ev, "main", "version", "Baseline", version=0)

        elif kind == "proposed" and node and node.kind == NodeKind.QUESTION:
            parent = by_id.get(node.parent_id) if node.parent_id else None
            lane = parent.label if parent and parent.label in open_lanes else "main"
            who = {"root": "Question", "user": "You asked", "followup": "Follow-up"}.get(node.origin, "Question")
            add(ev, lane, "question", node.text, node=label, detail=who)

        elif kind == "staffed" and node and node.kind == NodeKind.HYPOTHESIS:
            fork_id = surprise_row.get(label) if node.origin == "surprise" else None
            if fork_id is None and current_version in version_row:
                fork_id = version_row[current_version]["id"]
            detail = {"surprise": "from a surprise", "rebase": "rebased after a merge conflict"}.get(node.origin)
            row = add(ev, label, "start", node.text, node=label, detail=detail or f"from v{current_version}",
                      fork=fork_id)
            lane_start[label] = row
            open_lanes.add(label)

        elif kind in BRANCH_KINDS and label not in open_lanes:
            continue  # a lane we aren't drawing (dropped by a requeue, or not yet staffed)

        elif kind == "preregistered":
            start = lane_start[label]
            start["kind"] = "prereg"
            start["detail"] = without_label(ev["message"], label).replace("locked its pre-registration", "pre-registered")

        elif kind == "commit":
            m = re.match(rf"{re.escape(label)} committed (\w+): (?:{re.escape(label)}: )?(.*)", ev["message"])
            title = f"Commit {m.group(1)}: {m.group(2)}" if m else without_label(ev["message"], label)
            add(ev, label, "commit", title, node=label)

        elif kind == "sweep":
            add(ev, label, "sweep", without_label(ev["message"], label).capitalize(), node=label)

        elif kind == "verdict":
            verdict = data.get("verdict", "")
            last_verdict[label] = verdict
            tone = {"supported": "good", "refuted": "bad"}.get(verdict, "warn")
            title = verdict.capitalize() if verdict else without_label(ev["message"], label)
            p = data.get("primary") or {}
            if p:
                title += f": Δ{p['metric']} {p['effect']:+.4g} [{p['ci_low']:+.4g}, {p['ci_high']:+.4g}], n={p['n_treatment']}"
            add(ev, label, "verdict", title, node=label, detail=data.get("reason"), tone=tone)

        elif kind == "surprise":
            child = data.get("child") or (re.search(r"-> (\S+)$", ev["message"]) or [None, None])[1]
            observation = data.get("observation") or without_label(ev["message"], label).removeprefix("noticed: ")
            row = add(ev, label, "surprise", f"Surprise → {child}", node=label, detail=observation, tone="warn")
            if child:
                surprise_row[child] = row["id"]

        elif kind == "phase" and node and node.kind == NodeKind.HYPOTHESIS:
            to = data.get("to") or ev["message"].rsplit("-> ", 1)[-1]
            if to == "conclude":
                prediction = (_json(node.discovery) or {}).get("prediction")
                expected = bool(prediction) and not prediction["surprising"]
                add(ev, label, "analysis", "As predicted" if expected else "Analysis written", node=label,
                    detail=(node.analysis or "").split("\n")[0][:240] or None)
            elif to == "done":
                verdict = last_verdict.get(label)
                if verdict == "supported":
                    add(ev, label, "waiting", "Awaiting replication", node=label)
                else:
                    terminal = {"refuted": ("Closed: refuted", "bad"),
                                "inconclusive": ("Parked: inconclusive at the seed cap", "warn")}
                    title, tone = terminal.get(verdict, ("Closed", "bad"))
                    add(ev, label, "closed", title, node=label, tone=tone, ends=True)
                    end_lane(label)

        elif kind == "replicating":
            add(ev, label, "replicating", without_label(ev["message"], label).capitalize(), node=label)

        elif kind in ("replication_failed", "conflict", "closed", "agent_failed"):
            titles = {"replication_failed": "Failed replication", "conflict": "Merge conflict",
                      "closed": "Closed", "agent_failed": "Agent failed"}
            add(ev, label, "closed", titles[kind], node=label, detail=without_label(ev["message"], label),
                tone="bad", ends=True)
            end_lane(label)

        elif kind == "merged":
            finding = data.get("finding")
            current_version = finding_versions.get(finding, current_version + 1)
            row = add(ev, "main", "merge", f"{finding} merged from {label}" if finding else f"Merged {label}",
                      node=label, detail=node.text, tone="good", joins=[label], version=current_version,
                      finding=finding)
            version_row[current_version] = row
            end_lane(label)

        elif kind == "established":
            finding = data.get("finding")
            add(ev, label, "finding", f"Recorded as {finding}" if finding else "Recorded", node=label,
                detail="Explanation finding (ledger only)", tone="good", ends=True, finding=finding)
            end_lane(label)

        elif kind == "reverted":
            m = re.search(r"main is now v(\d+)", ev["message"])
            current_version = int(m.group(1)) if m else current_version + 1
            finding = next((f.label for f in store.findings(pid) if f.node_id == ev["node_id"]), None)
            row = add(ev, "main", "revert", f"Reverted {finding or label}", node=label,
                      detail="Failed its Doubt retest", tone="bad", version=current_version, finding=finding)
            version_row[current_version] = row

        elif kind in ("doubting", "doubt_passed", "doubt_failed", "doubt_unresolved"):
            tone = {"doubt_passed": "good", "doubt_failed": "bad", "doubt_unresolved": "warn"}.get(kind, "neutral")
            head, _, rest = ev["message"].partition(": ")
            finding = next((f.label for f in store.findings(pid) if f.node_id == ev["node_id"]), None)
            title = f"Doubt: retesting {head}" if kind == "doubting" else head
            add(ev, "main", "doubt", title, node=label, tone=tone, detail=rest or None, finding=finding)

        elif kind == "version":
            v = data.get("version")
            row = version_row.get(v)
            if row is not None:
                row["metrics"] = {"val": data.get("val"), "test": data.get("test")}

        elif kind == "requeued" and node and node.kind == NodeKind.HYPOTHESIS:
            rows[:] = [r for r in rows if r["lane"] != label]
            lane_start.pop(label, None)
            last_verdict.pop(label, None)
            end_lane(label)

    for row in rows:
        if row["lane"] != "main":
            row["status"] = by_label[row["lane"]].status
    return rows


# --------------------------------------------------------------- the window


def project_state(store: Store, pid: int, *, running: bool = False, held: bool = False) -> dict:
    by_id = {n.id: n for n in store.nodes(pid)}
    events = store.events(pid)
    return clean({
        "project": project_summary(store, pid, running=running, held=held),
        "timeline": timeline(store, pid),
        "queue": queue(store, pid),
        "nodes": [node_summary(n, by_id) for n in by_id.values()],
        "findings": findings(store, pid),
        "versions": versions(store, pid),
        "last_event": events[-1]["id"] if events else 0,
    })


def _agents_dir(store: Store, pid: int, label: str) -> Path:
    return Path(store.project(pid)["repo_path"]).parent / "agents" / label


def node_detail(store: Store, pid: int, label: str) -> dict:
    node = store.node_by_label(pid, label)
    by_id = {n.id: n for n in store.nodes(pid)}
    detail = node_summary(node, by_id)

    prereg = store.prereg(node.id)
    detail["preregistration"] = None if prereg is None else {
        "body": _json(prereg["body"]), "sha256": prereg["sha256"], "commit": prereg["commit_sha"],
        "locked_at": prereg["locked_at"],
    }
    detail["analysis"] = node.analysis
    discovery = _json(node.discovery) or {}
    detail["prediction"] = discovery.get("prediction")  # each metric's change against the pre-registered range
    detail["sweep"] = discovery.get("sweep")  # every setting a sweep ran, and which one was judged
    detail["branch"] = node.branch
    detail["commits"] = {"baseline": node.baseline_commit, "preregistration": node.prereg_commit,
                         "treatment": node.treatment_commit}
    commit_versions = {v["commit_sha"]: v["version"] for v in store.versions(pid)}
    detail["baseline_version"] = commit_versions.get(node.baseline_commit)

    detail["results"] = None
    if node.discovery and node.treatment_commit and node.baseline_commit:
        seeds = list(range(node.seeds_used))
        treatment, _ = store.values(node.treatment_commit, seeds, "val")
        baseline, _ = store.values(node.baseline_commit, seeds, "val")
        detail["results"] = {"split": "val", "seeds": seeds, "treatment": treatment, "baseline": baseline}

    detail["diff"] = None
    if node.baseline_commit and node.treatment_commit:
        try:
            repo = Repo(store.project(pid)["repo_path"])
            diff = repo.git("diff", node.baseline_commit, node.treatment_commit, "--", ".", f":(exclude){PROTECTED_DIR}")
            detail["diff"] = diff if len(diff) <= DIFF_LIMIT else diff[:DIFF_LIMIT] + "\n… (diff truncated)"
        except GitError:
            pass

    finding = next((f for f in store.findings(pid) if f.node_id == node.id), None)
    detail["finding"] = finding.label if finding else None
    detail["children"] = [node_summary(n, by_id) for n in by_id.values() if n.parent_id == node.id]
    detail["events"] = [{"id": e["id"], "kind": e["kind"], "message": e["message"], "ts": e["ts"]}
                        for e in store.events(pid) if e["node_id"] == node.id]

    sessions = []
    for e in store.events(pid):
        if e["node_id"] != node.id or e["kind"] != "agent":
            continue
        d = _event_data(e)
        phase = d.get("phase") or (re.match(rf"{re.escape(label)} (\w+):", e["message"]) or [None, None])[1]
        summary = e["message"].split(". ", 1)[1] if ". " in e["message"] else e["message"]
        sessions.append({"phase": phase, "turns": d.get("num_turns"), "duration_ms": d.get("duration_ms"),
                         "cost_usd": d.get("cost_usd"), "summary": summary, "ts": e["ts"]})
    agents_dir = _agents_dir(store, pid, label)
    detail["sessions"] = sessions
    detail["transcripts"] = sorted(p.stem for p in agents_dir.glob("*.jsonl")) if agents_dir.exists() else []
    return clean(detail)


def _short(text: str, limit: int = TRANSCRIPT_TEXT_LIMIT) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def transcript(store: Store, pid: int, label: str, phase: str) -> list[dict]:
    """A Claude Code transcript reduced to what a person reads: messages, tool calls, results."""
    if not re.fullmatch(r"[a-z]+", phase):
        raise KeyError(phase)
    store.node_by_label(pid, label)  # raises for unknown nodes
    path = _agents_dir(store, pid, label) / f"{phase}.jsonl"
    if not path.exists():
        raise KeyError(phase)
    out: list[dict] = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        t = e.get("type")
        if t == "system" and e.get("subtype") == "init":
            out.append({"kind": "init", "text": f"{e.get('model')} · {e.get('permissionMode')} · "
                                                f"tools: {', '.join(e.get('tools') or [])}"})
        elif t == "assistant":
            for c in e.get("message", {}).get("content", []):
                if c.get("type") == "text" and c.get("text", "").strip():
                    out.append({"kind": "text", "text": _short(c["text"].strip())})
                elif c.get("type") == "tool_use":
                    name = c.get("name", "").removeprefix("mcp__autoresearch__")
                    out.append({"kind": "tool", "name": name, "text": _short(json.dumps(c.get("input"), indent=1))})
        elif t == "user":
            content = e.get("message", {}).get("content")
            if isinstance(content, list):
                for c in content:
                    if c.get("type") != "tool_result":
                        continue
                    body = c.get("content")
                    if isinstance(body, list):
                        body = "\n".join(x.get("text", "") for x in body if isinstance(x, dict))
                    out.append({"kind": "result", "text": _short(str(body or "")), "error": bool(c.get("is_error"))})
            elif isinstance(content, str) and content.strip():
                out.append({"kind": "prompt", "text": _short(content.strip())})
        elif t == "result":
            out.append({"kind": "done", "text": _short(str(e.get("result") or "")), "turns": e.get("num_turns"),
                        "cost_usd": e.get("total_cost_usd"), "duration_ms": e.get("duration_ms"),
                        "error": bool(e.get("is_error"))})
    return clean(out)
