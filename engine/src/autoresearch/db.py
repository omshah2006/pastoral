"""SQLite storage for projects, the research graph, runs, findings, and events.

One connection, used from the engine's event-loop thread only.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .models import Finding, Node

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    repo_path TEXT NOT NULL,
    contract TEXT NOT NULL,
    budget INTEGER NOT NULL,  -- agents working at once
    spent INTEGER NOT NULL DEFAULT 0,  -- unused: from when the budget was a lifetime total
    next_fresh_seed INTEGER NOT NULL DEFAULT 10000,
    agent TEXT NOT NULL DEFAULT 'claude',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS nodes (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    parent_id INTEGER REFERENCES nodes(id),
    origin TEXT NOT NULL,
    text TEXT NOT NULL,
    hypothesis_type TEXT,
    normalized TEXT NOT NULL,
    phase TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT,
    relevance REAL NOT NULL,
    decisiveness REAL NOT NULL,
    est_cost REAL NOT NULL,
    score REAL NOT NULL,
    rank_override INTEGER,
    duplicate_of INTEGER REFERENCES nodes(id),
    branch TEXT,
    baseline_commit TEXT,
    prereg_commit TEXT,
    treatment_commit TEXT,
    seeds_used INTEGER NOT NULL DEFAULT 0,
    verdict TEXT,
    discovery TEXT,
    replication TEXT,
    analysis TEXT,
    agent_session TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    lever TEXT,  -- the setting, component or method a hypothesis changes
    UNIQUE (project_id, label)
);
CREATE TABLE IF NOT EXISTS preregistrations (
    node_id INTEGER PRIMARY KEY REFERENCES nodes(id),
    body TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    commit_sha TEXT NOT NULL,
    locked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seed_runs (
    commit_sha TEXT NOT NULL,
    seed INTEGER NOT NULL,
    split TEXT NOT NULL,
    ok INTEGER NOT NULL,
    error TEXT,
    log_path TEXT,
    PRIMARY KEY (commit_sha, seed, split)
);
CREATE TABLE IF NOT EXISTS metrics (
    commit_sha TEXT NOT NULL,
    seed INTEGER NOT NULL,
    split TEXT NOT NULL,
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (commit_sha, seed, split, metric)
);
CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    node_id INTEGER NOT NULL REFERENCES nodes(id),
    label TEXT NOT NULL,
    type TEXT NOT NULL,
    claim TEXT NOT NULL,
    metric TEXT NOT NULL,
    effect REAL NOT NULL,
    ci_low REAL NOT NULL,
    ci_high REAL NOT NULL,
    p_value REAL NOT NULL,
    n_seeds INTEGER NOT NULL,
    measured_on_version INTEGER NOT NULL,
    merge_commit TEXT,
    status TEXT NOT NULL,
    provenance TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, label)
);
CREATE TABLE IF NOT EXISTS baseline_versions (
    project_id INTEGER NOT NULL REFERENCES projects(id),
    version INTEGER NOT NULL,
    commit_sha TEXT NOT NULL,
    finding_id INTEGER REFERENCES findings(id),
    note TEXT,
    val TEXT,
    test TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_id, version)
);
CREATE TABLE IF NOT EXISTS merge_queue (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    kind TEXT NOT NULL,
    node_id INTEGER REFERENCES nodes(id),
    finding_id INTEGER REFERENCES findings(id),
    reason TEXT,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS doubts (
    id INTEGER PRIMARY KEY,
    finding_id INTEGER NOT NULL REFERENCES findings(id),
    reason TEXT,
    verdict TEXT NOT NULL,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    node_id INTEGER REFERENCES nodes(id),
    source TEXT NOT NULL,
    claim TEXT NOT NULL,
    setting TEXT,
    method TEXT,
    effect TEXT,
    citation TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL,
    node_id INTEGER,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    data TEXT,
    ts TEXT NOT NULL
);
"""

NODE_FIELDS = [f.name for f in fields(Node)]
FINDING_FIELDS = [f.name for f in fields(Finding)]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Store:
    def __init__(self, path: Path | str, *, check_same_thread: bool = True):
        self.conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=check_same_thread)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Add columns introduced after a database was created."""
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(nodes)")}
        if "agent_session" not in cols:
            self.conn.execute("ALTER TABLE nodes ADD COLUMN agent_session TEXT")
        if "lever" not in cols:
            self.conn.execute("ALTER TABLE nodes ADD COLUMN lever TEXT")
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(projects)")}
        if "agent" not in cols:
            self.conn.execute("ALTER TABLE projects ADD COLUMN agent TEXT NOT NULL DEFAULT 'claude'")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            if self.conn.execute("PRAGMA user_version").fetchone()[0] < 1:
                # Version 1: the budget used to be a lifetime total of agents and is now how many work at
                # once. An old total (say 30) would be far too many at once, so start existing projects slow.
                for row in self._all("SELECT id, budget FROM projects WHERE budget != 1"):
                    self.conn.execute("UPDATE projects SET budget = 1 WHERE id = ?", (row["id"],))
                    self.insert_event(row["id"], None, "budget_set",
                                      f"The budget now means agents working at once rather than a lifetime total "
                                      f"(it was {row['budget']} in total), so it was set to 1 agent at once. "
                                      f"Change it with Agents in the toolbar.", None)
                self.conn.execute("PRAGMA user_version = 1")
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise

    def close(self) -> None:
        self.conn.close()

    def _one(self, sql: str, args: Iterable[Any] = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, tuple(args)).fetchone()

    def _all(self, sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, tuple(args)).fetchall()

    # -- projects ---------------------------------------------------------

    def create_project(self, name: str, repo_path: str, contract_json: str, budget: int) -> int:
        cur = self.conn.execute(
            "INSERT INTO projects (name, repo_path, contract, budget, created_at) VALUES (?, ?, ?, ?, ?)",
            (name, repo_path, contract_json, budget, now()),
        )
        return int(cur.lastrowid)

    def project(self, pid: int) -> sqlite3.Row:
        row = self._one("SELECT * FROM projects WHERE id = ?", (pid,))
        if row is None:
            raise KeyError(f"no project {pid}")
        return row

    def project_by_name(self, name: str) -> sqlite3.Row | None:
        return self._one("SELECT * FROM projects WHERE name = ?", (name,))

    def projects(self) -> list[sqlite3.Row]:
        return self._all("SELECT * FROM projects ORDER BY id")

    def set_agent(self, pid: int, agent: str) -> None:
        """Which agents staff this project: 'claude' or 'scripted' (the toy demo's script)."""
        self.conn.execute("UPDATE projects SET agent = ? WHERE id = ?", (agent, pid))

    def set_budget(self, pid: int, budget: int) -> None:
        self.conn.execute("UPDATE projects SET budget = ? WHERE id = ?", (budget, pid))

    def allocate_fresh_seeds(self, pid: int, k: int) -> list[int]:
        start = int(self.project(pid)["next_fresh_seed"])
        self.conn.execute("UPDATE projects SET next_fresh_seed = ? WHERE id = ?", (start + k, pid))
        return list(range(start, start + k))

    # -- nodes ------------------------------------------------------------

    def insert_node(self, **values: Any) -> Node:
        pid, kind = values["project_id"], values["kind"]
        count = self._one("SELECT COUNT(*) FROM nodes WHERE project_id = ? AND kind = ?", (pid, kind))[0]
        values["label"] = ("Q" if kind == "question" else "H") + str(count + 1)
        values.setdefault("created_at", now())
        values.setdefault("updated_at", values["created_at"])
        cols = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        cur = self.conn.execute(f"INSERT INTO nodes ({cols}) VALUES ({marks})", tuple(values.values()))
        return self.node(int(cur.lastrowid))

    def node(self, node_id: int) -> Node:
        row = self._one("SELECT * FROM nodes WHERE id = ?", (node_id,))
        if row is None:
            raise KeyError(f"no node {node_id}")
        return Node(**{k: row[k] for k in NODE_FIELDS})

    def node_by_label(self, pid: int, label: str) -> Node:
        row = self._one("SELECT id FROM nodes WHERE project_id = ? AND label = ?", (pid, label))
        if row is None:
            raise KeyError(f"no node {label}")
        return self.node(row["id"])

    def nodes(self, pid: int, *, kind: str | None = None, status: str | None = None) -> list[Node]:
        sql, args = "SELECT id FROM nodes WHERE project_id = ?", [pid]
        if kind:
            sql, args = sql + " AND kind = ?", args + [kind]
        if status:
            sql, args = sql + " AND status = ?", args + [status]
        return [self.node(r["id"]) for r in self._all(sql + " ORDER BY id", args)]

    def update_node(self, node_id: int, **values: Any) -> None:
        values["updated_at"] = now()
        sets = ", ".join(f"{k} = ?" for k in values)
        self.conn.execute(f"UPDATE nodes SET {sets} WHERE id = ?", (*values.values(), node_id))

    def find_original(self, pid: int, kind: str, normalized: str) -> Node | None:
        row = self._one(
            "SELECT id FROM nodes WHERE project_id = ? AND kind = ? AND normalized = ? AND duplicate_of IS NULL "
            "ORDER BY id LIMIT 1",
            (pid, kind, normalized),
        )
        return self.node(row["id"]) if row else None

    # -- pre-registrations --------------------------------------------------

    def delete_prereg(self, node_id: int) -> None:
        self.conn.execute("DELETE FROM preregistrations WHERE node_id = ?", (node_id,))

    def save_prereg(self, node_id: int, body: str, sha256: str, commit_sha: str) -> None:
        self.conn.execute(
            "INSERT INTO preregistrations (node_id, body, sha256, commit_sha, locked_at) VALUES (?, ?, ?, ?, ?)",
            (node_id, body, sha256, commit_sha, now()),
        )

    def prereg(self, node_id: int) -> sqlite3.Row | None:
        return self._one("SELECT * FROM preregistrations WHERE node_id = ?", (node_id,))

    # -- runs ---------------------------------------------------------------

    def has_run(self, commit_sha: str, seed: int, splits: Iterable[str]) -> bool:
        splits = list(splits)
        marks = ", ".join("?" for _ in splits)
        n = self._one(
            f"SELECT COUNT(*) FROM seed_runs WHERE commit_sha = ? AND seed = ? AND split IN ({marks})",
            (commit_sha, seed, *splits),
        )[0]
        return n == len(splits)

    def record_run(self, commit_sha: str, seed: int, splits: Iterable[str], ok: bool,
                   metrics: dict[str, dict[str, float]], error: str | None, log_path: str | None) -> None:
        for split in splits:
            self.conn.execute(
                "INSERT OR REPLACE INTO seed_runs (commit_sha, seed, split, ok, error, log_path) VALUES (?, ?, ?, ?, ?, ?)",
                (commit_sha, seed, split, int(ok), error, log_path),
            )
            for metric, value in metrics.get(split, {}).items():
                self.conn.execute(
                    "INSERT OR REPLACE INTO metrics (commit_sha, seed, split, metric, value) VALUES (?, ?, ?, ?, ?)",
                    (commit_sha, seed, split, metric, value),
                )

    def values(self, commit_sha: str, seeds: Iterable[int], split: str) -> tuple[dict[str, list[float]], dict[int, str]]:
        """Per-metric values aligned by seed, and {seed: error} for seeds that failed."""
        per_seed: list[dict[str, float]] = []
        failed: dict[int, str] = {}
        for seed in seeds:
            run = self._one(
                "SELECT ok, error FROM seed_runs WHERE commit_sha = ? AND seed = ? AND split = ?",
                (commit_sha, seed, split),
            )
            if run is None or not run["ok"]:
                failed[seed] = run["error"] if run else "missing"
                continue
            rows = self._all(
                "SELECT metric, value FROM metrics WHERE commit_sha = ? AND seed = ? AND split = ?",
                (commit_sha, seed, split),
            )
            per_seed.append({r["metric"]: r["value"] for r in rows})
        if not per_seed:
            return {}, failed
        common = set.intersection(*(set(d) for d in per_seed))
        return {m: [d[m] for d in per_seed] for m in sorted(common)}, failed

    # -- findings -------------------------------------------------------------

    def insert_finding(self, **values: Any) -> Finding:
        count = self._one("SELECT COUNT(*) FROM findings WHERE project_id = ?", (values["project_id"],))[0]
        values["label"] = f"F{count + 1}"
        values.setdefault("created_at", now())
        cols = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        cur = self.conn.execute(f"INSERT INTO findings ({cols}) VALUES ({marks})", tuple(values.values()))
        return self.finding(int(cur.lastrowid))

    def finding(self, finding_id: int) -> Finding:
        row = self._one("SELECT * FROM findings WHERE id = ?", (finding_id,))
        if row is None:
            raise KeyError(f"no finding {finding_id}")
        return Finding(**{k: row[k] for k in FINDING_FIELDS})

    def finding_by_label(self, pid: int, label: str) -> Finding:
        row = self._one("SELECT id FROM findings WHERE project_id = ? AND label = ?", (pid, label))
        if row is None:
            raise KeyError(f"no finding {label}")
        return self.finding(row["id"])

    def findings(self, pid: int) -> list[Finding]:
        return [self.finding(r["id"]) for r in self._all("SELECT id FROM findings WHERE project_id = ? ORDER BY id", (pid,))]

    def update_finding(self, finding_id: int, **values: Any) -> None:
        sets = ", ".join(f"{k} = ?" for k in values)
        self.conn.execute(f"UPDATE findings SET {sets} WHERE id = ?", (*values.values(), finding_id))

    # -- baseline versions ------------------------------------------------------

    def add_version(self, pid: int, version: int, commit_sha: str, finding_id: int | None, note: str) -> None:
        self.conn.execute(
            "INSERT INTO baseline_versions (project_id, version, commit_sha, finding_id, note, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (pid, version, commit_sha, finding_id, note, now()),
        )

    def current_version(self, pid: int) -> int:
        return int(self._one("SELECT MAX(version) FROM baseline_versions WHERE project_id = ?", (pid,))[0])

    def version(self, pid: int, version: int) -> sqlite3.Row:
        return self._one("SELECT * FROM baseline_versions WHERE project_id = ? AND version = ?", (pid, version))

    def versions(self, pid: int) -> list[sqlite3.Row]:
        return self._all("SELECT * FROM baseline_versions WHERE project_id = ? ORDER BY version", (pid,))

    def set_version_metrics(self, pid: int, version: int, val: dict, test: dict) -> None:
        self.conn.execute(
            "UPDATE baseline_versions SET val = ?, test = ? WHERE project_id = ? AND version = ?",
            (json.dumps(val), json.dumps(test), pid, version),
        )

    # -- merge queue ------------------------------------------------------------

    def enqueue_merge(self, pid: int, kind: str, *, node_id: int | None = None,
                      finding_id: int | None = None, reason: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO merge_queue (project_id, kind, node_id, finding_id, reason, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, 'pending', ?)",
            (pid, kind, node_id, finding_id, reason, now()),
        )
        return int(cur.lastrowid)

    def next_merge_item(self, pid: int) -> sqlite3.Row | None:
        return self._one("SELECT * FROM merge_queue WHERE project_id = ? AND status = 'pending' ORDER BY id LIMIT 1", (pid,))

    def pending_merges(self, pid: int) -> int:
        return int(self._one("SELECT COUNT(*) FROM merge_queue WHERE project_id = ? AND status = 'pending'", (pid,))[0])

    def set_merge_status(self, item_id: int, status: str) -> None:
        self.conn.execute("UPDATE merge_queue SET status = ? WHERE id = ?", (status, item_id))

    # -- doubts, claims ------------------------------------------------------

    def record_doubt(self, finding_id: int, reason: str, verdict: str, result: dict) -> None:
        self.conn.execute(
            "INSERT INTO doubts (finding_id, reason, verdict, result, created_at) VALUES (?, ?, ?, ?, ?)",
            (finding_id, reason, verdict, json.dumps(result), now()),
        )

    def doubts(self, finding_id: int) -> list[sqlite3.Row]:
        return self._all("SELECT * FROM doubts WHERE finding_id = ? ORDER BY id", (finding_id,))

    def insert_claim(self, pid: int, node_id: int | None, source: str, claim: str, **extra: str) -> None:
        self.conn.execute(
            "INSERT INTO claims (project_id, node_id, source, claim, setting, method, effect, citation, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pid, node_id, source, claim, extra.get("setting", ""), extra.get("method", ""),
             extra.get("effect", ""), extra.get("citation", ""), now()),
        )

    def claims(self, pid: int) -> list[sqlite3.Row]:
        return self._all("SELECT * FROM claims WHERE project_id = ? ORDER BY id", (pid,))

    # -- events ------------------------------------------------------------------

    def insert_event(self, pid: int, node_id: int | None, kind: str, message: str, data: dict | None) -> dict:
        ts = now()
        cur = self.conn.execute(
            "INSERT INTO events (project_id, node_id, kind, message, data, ts) VALUES (?, ?, ?, ?, ?, ?)",
            (pid, node_id, kind, message, json.dumps(data) if data is not None else None, ts),
        )
        return {"id": cur.lastrowid, "project_id": pid, "node_id": node_id, "kind": kind,
                "message": message, "data": data, "ts": ts}

    def events(self, pid: int, after_id: int = 0) -> list[sqlite3.Row]:
        return self._all("SELECT * FROM events WHERE project_id = ? AND id > ? ORDER BY id", (pid, after_id))
