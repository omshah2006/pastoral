"""The local service the Mac app talks to: auth, snapshots, commands and live events."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from autoresearch import demo, views
from autoresearch.engine import Engine
from autoresearch.server import Service, create_app

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def wait_idle(client: TestClient, pid: int, timeout: float = 120.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.get(f"/api/projects/{pid}", headers=AUTH).json()
        if not state["project"]["running"]:
            return state
        time.sleep(0.2)
    raise AssertionError("project is still running")


def test_every_endpoint_needs_the_token(tmp_path):
    with TestClient(create_app(Service(tmp_path), TOKEN)) as c:
        assert c.get("/api/projects").status_code == 401
        assert c.get("/api/projects", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert c.post("/api/projects", json={"name": "x", "example": "toy", "budget": 1}).status_code == 401
        assert c.get("/api/projects", headers=AUTH).json() == []
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect("/api/events") as ws:
                ws.receive_json()


def test_bad_requests_are_refused(tmp_path):
    with TestClient(create_app(Service(tmp_path), TOKEN)) as c:
        def create(**body):
            return c.post("/api/projects", json=body, headers=AUTH)
        assert create(name="../escape", example="toy", budget=5).status_code == 400
        assert create(name="ok", example="toy", budget=0).status_code == 400
        assert create(name="ok", baseline=str(tmp_path / "missing"), question="q", budget=5,
                      contract={"metrics": [{"name": "loss", "direction": "min", "min_effect": 0.01}]}).status_code == 400
        assert create(name="ok", baseline=str(demo.EXAMPLE), question="q", budget=5, contract={}).status_code == 400
        assert c.get("/api/projects/99", headers=AUTH).status_code == 404


def test_toy_project_over_the_api(tmp_path):
    with TestClient(create_app(Service(tmp_path), TOKEN)) as c:
        with c.websocket_connect("/api/events", headers=AUTH) as ws:
            assert ws.receive_json()["type"] == "hello"
            r = c.post("/api/projects", json={"name": "toy", "example": "toy", "budget": 4}, headers=AUTH)
            assert r.status_code == 200, r.text
            pid = r.json()["id"]
            assert r.json()["agent"] == "scripted"

            seen = []
            while not any(m.get("type") == "event" and m["event"]["kind"] == "staffed" for m in seen):
                seen.append(ws.receive_json())
            assert {"type": "status", "project": pid, "running": True, "held": False} in seen

        state = wait_idle(c, pid)
        json.dumps(state, allow_nan=False)  # what the app decodes must be strict JSON
        project = state["project"]
        assert (project["version"], project["findings"], project["budget"]) == (2, 2, 4)
        assert "spent" not in project
        assert [v["version"] for v in state["versions"]] == [0, 1, 2]
        assert all(v["test"] is not None for v in state["versions"])

        rows = state["timeline"]
        merges = [r for r in rows if r["kind"] == "merge"]
        assert [(r["finding"], r["joins"]) for r in merges] == [("F1", ["H5"]), ("F2", ["H2"])]
        surprise = next(r for r in rows if r["kind"] == "surprise")
        h5_start = next(r for r in rows if r["lane"] == "H5" and r["fork"] is not None)
        assert h5_start["fork"] == surprise["id"]  # a surprise forks from the row where it was noticed
        for lane in {r["lane"] for r in rows} - {"main"}:
            ends = [r for r in rows if r["lane"] == lane and r["ends"]] + [r for r in merges if lane in r["joins"]]
            assert len(ends) == 1, lane  # every finished lane ends exactly once

        detail = c.get(f"/api/projects/{pid}/nodes/H5", headers=AUTH).json()
        assert detail["finding"] == "F1" and detail["preregistration"]["sha256"]
        assert '"feature_scaling": true' in detail["diff"]
        assert len(detail["results"]["treatment"]["loss"]) == len(detail["results"]["seeds"])
        assert c.get(f"/api/projects/{pid}/nodes/H5/transcripts/design", headers=AUTH).status_code == 404
        assert c.get(f"/api/projects/{pid}/nodes/H99", headers=AUTH).status_code == 404

        assert c.post(f"/api/projects/{pid}/budget", json={"budget": 0}, headers=AUTH).status_code == 400
        assert c.post(f"/api/projects/{pid}/budget", json={"budget": 2}, headers=AUTH).json() == {"budget": 2}
        assert c.get(f"/api/projects/{pid}", headers=AUTH).json()["project"]["budget"] == 2

        r = c.post(f"/api/projects/{pid}/findings/F1/doubt", json={}, headers=AUTH)
        assert r.status_code == 200, r.text
        state = wait_idle(c, pid)
        f1 = next(f for f in state["findings"] if f["label"] == "F1")
        assert f1["status"] == "established" and len(f1["doubts"]) == 1
        assert c.post(f"/api/projects/{pid}/findings/F9/doubt", json={}, headers=AUTH).status_code == 404

        r = c.post(f"/api/projects/{pid}/ask", json={"question": "Does the batch size matter?", "parent": "H2"},
                   headers=AUTH)
        label = r.json()["label"]
        state = wait_idle(c, pid)
        asked = next(n for n in state["nodes"] if n["label"] == label)
        assert (asked["origin"], asked["parent"], asked["status"]) == ("user", "H2", "done")

        listed = c.get("/api/projects", headers=AUTH).json()
        assert [p["name"] for p in listed] == ["toy"]


def test_pause_lets_work_in_progress_finish(tmp_path):
    engine = Engine(tmp_path, agents=demo.script)
    pid = engine.create_project("toy", baseline=demo.EXAMPLE, contract=demo.CONTRACT, question=demo.QUESTION,
                                budget=4)

    def pause_once_staffed(event: dict) -> None:
        if event["kind"] == "staffed":
            engine.hold(pid)

    engine.listeners.append(pause_once_staffed)
    asyncio.run(engine.run(pid))
    state = views.project_state(engine.store, pid)
    assert [e["message"].split()[0] for e in engine.store.events(pid) if e["kind"] == "staffed"] == ["Q1"]
    assert state["project"]["notice"]["kind"] == "held"  # Q1 finished; none of its hypotheses were staffed
    assert state["project"]["notice"]["message"].startswith("Paused. ")
    assert next(n for n in state["nodes"] if n["label"] == "Q1")["status"] == "done"
    assert all(q["status"] == "queued" for q in state["queue"]) and state["queue"]
    held = [e["message"] for e in engine.store.events(pid) if e["kind"] == "held"]
    assert len(held) == 2 and held[0].startswith("Paused: no new agents")  # once when asked, once at the end

    engine.listeners.clear()
    asyncio.run(engine.run(pid))  # the next run resumes
    assert views.project_summary(engine.store, pid)["findings"] == 2


def test_a_start_during_a_run_goes_round_once_more(tmp_path):
    """Work added while a run is winding down (past its last look at the queue) still gets picked up."""
    service = Service(tmp_path)
    pid = Engine(tmp_path, agents=demo.script).create_project(
        "toy", baseline=demo.EXAMPLE, contract=demo.CONTRACT, question=demo.QUESTION, budget=1)

    class Winding:
        _hold = False
        runs = 0

        async def run(self, pid: int) -> None:
            self.runs += 1
            if self.runs == 1:
                service.start(pid)  # arrives mid-run
            await asyncio.sleep(0)

    fake = Winding()
    service.engines[pid] = fake  # type: ignore[assignment]

    async def go() -> None:
        assert service.start(pid)
        await service.tasks[pid]

    asyncio.run(go())
    assert fake.runs == 2 and not service.running(pid)

    fake.runs, fake._hold = 0, True  # a pause stays a pause: no second pass
    asyncio.run(go())
    assert fake.runs == 1


def test_old_lifetime_budgets_start_at_one_agent_at_once(tmp_path):
    import sqlite3

    from autoresearch.db import Store
    from autoresearch.views import project_summary

    engine = Engine(tmp_path, agents=demo.script)
    pid = engine.create_project("toy", baseline=demo.EXAMPLE, contract=demo.CONTRACT, question=demo.QUESTION,
                                budget=30)
    engine.store.insert_event(pid, None, "budget", "Out of budget: 3 ideas queued. Raise the budget to continue.", None)
    engine.store.close()
    with sqlite3.connect(tmp_path / "autoresearch.db") as conn:  # as a database from before the switch
        conn.execute("PRAGMA user_version = 0")
    store = Store(tmp_path / "autoresearch.db")
    assert store.project(pid)["budget"] == 1
    assert "it was 30 in total" in store.events(pid)[-1]["message"]
    assert project_summary(store, pid)["notice"] is None  # an old out-of-budget notice no longer shows
    store.set_budget(pid, 3)
    store.close()
    assert Store(tmp_path / "autoresearch.db").project(pid)["budget"] == 3  # the upgrade runs once only
    fresh = Store(tmp_path / "new.db")
    assert fresh.conn.execute("PRAGMA user_version").fetchone()[0] == 1
