"""Plain-text views of a project: the research graph, findings, and progress.

These are stand-ins for the Mac app's panels, useful in the terminal and in tests.
"""

from __future__ import annotations

import json

from .engine import Engine
from .models import Node, NodeKind, Status

STATUS_MARK = {
    Status.QUEUED: "·",
    Status.ACTIVE: "▶",
    Status.AWAITING_MERGE: "⧗",
    Status.MERGED: "✔",
    Status.CLOSED: "✘",
    Status.PARKED: "‖",
    Status.REVERTED: "↺",
    Status.DUPLICATE: "=",
    Status.DONE: "?",
}


def _shorten(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def _node_line(n: Node) -> str:
    mark = STATUS_MARK.get(n.status, " ")
    head = f"{mark} {n.label:<4} {_shorten(n.text, 58):<58}"
    if n.kind == NodeKind.QUESTION:
        return f"{head}  {n.reason or n.status}"
    detail = n.status
    if n.discovery:
        d = json.loads(n.discovery)["primary"]
        detail += f"  {d['metric']} improvement {d['effect']:+.4f} [{d['ci_low']:+.4f}, {d['ci_high']:+.4f}] p={d['p_value']:.2g}"
    if n.origin in ("surprise", "rebase"):
        detail += f"  ({n.origin})"
    return f"{head}  {detail}"


def graph(engine: Engine, pid: int) -> str:
    nodes = engine.store.nodes(pid)
    children: dict[int | None, list[Node]] = {}
    for n in nodes:
        children.setdefault(n.parent_id, []).append(n)
    lines: list[str] = []

    def walk(n: Node, prefix: str, last: bool, root: bool) -> None:
        lines.append(_node_line(n) if root else f"{prefix}{'└─ ' if last else '├─ '}{_node_line(n)}")
        if n.reason and n.kind == NodeKind.HYPOTHESIS and n.status not in (Status.QUEUED, Status.ACTIVE):
            pad = prefix + ("" if root else ("   " if last else "│  "))
            lines.append(f"{pad}{'   ' if not children.get(n.id) else '│  '}  ↳ {_shorten(n.reason, 100)}")
        kids = children.get(n.id, [])
        for i, child in enumerate(kids):
            walk(child, prefix + ("" if root else ("   " if last else "│  ")), i == len(kids) - 1, False)

    for r in children.get(None, []):
        walk(r, "", True, True)
    return "\n".join(lines)


def findings(engine: Engine, pid: int) -> str:
    rows = engine.store.findings(pid)
    if not rows:
        return "No findings yet."
    out = []
    for f in rows:
        stale = "  STALE" if engine.is_stale(pid, f) else ""
        node = engine.store.node(f.node_id)
        doubts = engine.store.doubts(f.id)
        doubt = f"  Doubt: {doubts[-1]['verdict']}" if doubts else ""
        sources = json.loads(f.novelty_sources) if f.novelty_sources else []
        novelty = (f"\n     novelty: {f.novelty}" + (f" ({sources[0]['title']})" if sources else "")
                   + (f". {f.novelty_note}" if f.novelty_note else "")) if f.novelty else ""
        out.append(
            f"{f.label} [{f.status}{stale}] {f.claim}\n"
            f"     {f.type}; {f.metric} {'improvement' if f.type == 'improvement' else 'effect'} {f.effect:+.4f}, 90% CI [{f.ci_low:+.4f}, {f.ci_high:+.4f}], "
            f"p={f.p_value:.2g}, n={f.n_seeds}/arm, last measured on v{f.measured_on_version} (from {node.label}){doubt}"
            f"{novelty}"
        )
    return "\n".join(out)


def progress(engine: Engine, pid: int) -> str:
    contract = engine.runtime(pid).contract
    if not contract.has_target:
        return "\n".join(f"v{v['version']:<8}{v['note']}" for v in engine.store.versions(pid))
    primary = contract.primary.name
    out = [f"{'version':<9}{'val ' + primary:>12}{'test ' + primary:>13}  change"]
    for v in engine.store.versions(pid):
        val = json.loads(v["val"])[primary] if v["val"] else float("nan")
        test = json.loads(v["test"])[primary] if v["test"] else float("nan")
        out.append(f"v{v['version']:<8}{val:>12.4f}{test:>13.4f}  {v['note']}")
    return "\n".join(out)


def summary(engine: Engine, pid: int) -> str:
    project = engine.store.project(pid)
    rt = engine.runtime(pid)
    return "\n\n".join([
        f"Project {project['name']}: up to {project['budget']} agents at once",
        "RESEARCH GRAPH\n" + graph(engine, pid),
        "FINDINGS\n" + findings(engine, pid),
        "PROGRESS (test is scored only at merges; agents never see it)\n" + progress(engine, pid),
        "GIT GRAPH (experiment repo)\n" + rt.repo.graph(),
    ])
