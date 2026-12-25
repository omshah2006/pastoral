"""Limits across all projects: how many AI agents work at once, and what they've used today.

Each project's own number (agents at once) still applies; this cap is on their total, so several running
projects can't use the Claude plan's usage faster than you want. A project held back by the cap waits for
an agent to free up anywhere, rather than ending its run.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .db import Store
    from .engine import Engine

FILE = "limits.json"


@dataclass
class Limits:
    max_agents: int = 0  # agents working at once across all projects; 0 means no cap beyond each project's own

    @classmethod
    def load(cls, home: Path) -> "Limits":
        try:
            raw = json.loads((Path(home) / FILE).read_text())
            return cls(max_agents=int(raw.get("max_agents", 0)))
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, home: Path) -> None:
        path = Path(home) / FILE
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2) + "\n")
        tmp.replace(path)


def validate(changes: dict, current: Limits) -> Limits:
    value = changes.get("max_agents", current.max_agents)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 1000:
        raise ValueError("max_agents is a whole number from 0 (no cap) to 1000")
    return Limits(max_agents=value)


class AgentGate:
    """Shared by every project's engine: whether one more agent may start."""

    def __init__(self, home: Path):
        self.home = Path(home)
        self.engines: list["Engine"] = []

    def add(self, engine: "Engine") -> None:
        self.engines.append(engine)
        engine.gate = self

    def working(self) -> int:
        return sum(e.agents_working for e in self.engines)

    def limit(self) -> int:
        return Limits.load(self.home).max_agents

    def allows(self) -> bool:
        cap = self.limit()
        return cap <= 0 or self.working() < cap

    def changed(self) -> None:
        """An agent finished or the cap changed: every project looks at its queue again."""
        for e in self.engines:
            e._poke()


def _local_midnight_utc() -> str:
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(timezone.utc).isoformat()


def agent_usage_today(store: "Store") -> dict:
    """Claude Code calls since local midnight, across projects: calls, agent hours, and Claude Code's own cost
    estimate at API rates (a measure of usage; the plan bills by its limits, not these dollars)."""
    rows = store.conn.execute(
        "SELECT project_id, data FROM events WHERE kind = 'agent' AND ts >= ?", (_local_midnight_utc(),)
    ).fetchall()
    calls, ms, cost = 0, 0, 0.0
    by_project: dict[int, int] = {}
    for pid, data in rows:
        try:
            d = json.loads(data) if data else {}
        except ValueError:
            d = {}
        calls += 1
        ms += int(d.get("duration_ms") or 0)
        cost += float(d.get("cost_usd") or 0)
        by_project[pid] = by_project.get(pid, 0) + 1
    pauses = store.conn.execute(
        "SELECT project_id, message, ts FROM events WHERE kind = 'paused' AND message LIKE 'Agents are unavailable%' "
        "AND ts >= ? ORDER BY id DESC LIMIT 1", (_local_midnight_utc(),)
    ).fetchone()
    return {"calls_today": calls, "agent_hours_today": round(ms / 3_600_000, 2), "api_usd_today": round(cost, 2),
            "calls_by_project": [{"project": store.project(pid)["name"], "calls": n} for pid, n in sorted(by_project.items())],
            "last_unavailable": {"message": pauses[1], "ts": pauses[2]} if pauses else None}
