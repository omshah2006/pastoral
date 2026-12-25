"""The local service the Mac app talks to: auth, snapshots, commands and live events."""

from __future__ import annotations

import asyncio
import json
import shutil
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

        async def run(self, pid: int, restart: bool = True) -> None:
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


def test_bad_numbers_and_shapes_are_400s_not_500s(tmp_path):
    """Whatever the input, the app gets a status it can act on and a JSON error it can show."""
    with TestClient(create_app(Service(tmp_path), TOKEN), raise_server_exceptions=False) as c:
        def post(path, raw):
            return c.post(path, content=raw, headers=AUTH | {"content-type": "application/json"})

        def refused(r, status=400):
            assert r.status_code == status, r.text
            assert "error" in r.json()

        for budget in [b"1e999", b"-Infinity", b"NaN", b"100000000000000000000000000000", b"2.5", b"true", b"[2]"]:
            refused(post("/api/projects", b'{"name": "toy", "example": "toy", "budget": %s}' % budget))
        refused(post("/api/projects", b"[" * 100_000 + b"]" * 100_000))
        refused(c.post("/api/projects", json={"name": "c", "baseline": str(demo.EXAMPLE), "question": "q",
                                               "budget": 1, "contract": [1]}, headers=AUTH))
        metric = {"name": "loss", "direction": "min", "min_effect": "nan"}
        refused(c.post("/api/projects", json={"name": "c", "baseline": str(demo.EXAMPLE), "question": "q",
                                               "budget": 1, "contract": {"metrics": [metric]}}, headers=AUTH))
        refused(c.post("/api/projects", json={"name": "c", "baseline": "", "question": "q", "budget": 1,
                                               "contract": {"metrics": [metric | {"min_effect": 0.1}]}}, headers=AUTH))
        refused(c.get("/api/projects/99999999999999999999999", headers=AUTH), 404)
        refused(c.post("/api/projects/99999999999999999999999/run", headers=AUTH), 404)

        r = c.post("/api/projects", json={"name": "toy", "example": "toy", "budget": 1, "start": False}, headers=AUTH)
        pid = r.json()["id"]
        for budget in [b"1e999", b"100000000000000000000000000000", b"2.5", b"true", b"0"]:
            refused(post(f"/api/projects/{pid}/budget", b'{"budget": %s}' % budget))
        for rank in [b"1e999", b"-100000000000000000000000000000", b"1.5"]:
            refused(post(f"/api/projects/{pid}/rank", b'{"label": "Q1", "rank": %s}' % rank))
        for parent in [{"a": 1}, ["Q1"]]:
            refused(c.post(f"/api/projects/{pid}/ask", json={"question": "Why?", "parent": parent}, headers=AUTH))
        assert c.get(f"/api/projects/{pid}", headers=AUTH).json()["project"]["budget"] == 1


def test_an_unexpected_error_is_a_json_500_without_a_traceback(tmp_path, monkeypatch):
    service = Service(tmp_path)
    monkeypatch.setattr(service, "summaries", lambda: 1 / 0)
    with TestClient(create_app(service, TOKEN), raise_server_exceptions=False) as c:
        r = c.get("/api/projects", headers=AUTH)
    assert r.status_code == 500
    assert "ZeroDivisionError" in r.json()["error"] and "Traceback" not in r.text and TOKEN not in r.text


def test_a_failed_create_leaves_nothing_that_blocks_the_name(tmp_path, monkeypatch):
    baseline = tmp_path / "baseline"
    shutil.copytree(demo.EXAMPLE, baseline)
    (baseline / "data").symlink_to(tmp_path / "missing")  # can't be copied
    body = {"name": "mine", "baseline": str(baseline), "question": "What helps?", "budget": 1, "start": False,
            "contract": {"metrics": [{"name": "loss", "direction": "min", "min_effect": 0.01}]}}
    home = tmp_path / "home"
    with TestClient(create_app(Service(home), TOKEN), raise_server_exceptions=False) as c:
        r = c.post("/api/projects", json=body, headers=AUTH)
        assert r.status_code == 400 and "couldn't copy" in r.json()["error"], r.text
        assert not (home / "projects" / "mine").exists()

        def fail(*args, **kwargs):
            raise OSError("disk full")

        monkeypatch.setattr(Engine, "propose", fail)  # after the project's row is written
        (baseline / "data").unlink()
        assert c.post("/api/projects", json=body, headers=AUTH).status_code == 500
        assert not (home / "projects" / "mine").exists() and c.get("/api/projects", headers=AUTH).json() == []
        monkeypatch.undo()

        r = c.post("/api/projects", json=body, headers=AUTH)
        assert r.status_code == 200, r.text
        # A name that differs only in case maps to the same folder on a case-insensitive disk, so it's
        # refused on any disk, with a message that names the project it clashes with.
        r = c.post("/api/projects", json=body | {"name": "MINE"}, headers=AUTH)
        assert r.status_code == 400 and "'mine' already uses this name" in r.json()["error"], r.text


def test_run_after_pause_resumes(tmp_path):
    with TestClient(create_app(Service(tmp_path), TOKEN)) as c:
        pid = c.post("/api/projects", json={"name": "toy", "example": "toy", "budget": 4}, headers=AUTH).json()["id"]
        assert c.post(f"/api/projects/{pid}/pause", headers=AUTH).json() == {"held": True}
        assert c.post(f"/api/projects/{pid}/run", headers=AUTH).json() == {"started": True}
        project = c.get(f"/api/projects/{pid}", headers=AUTH).json()["project"]
        assert project["running"] and not project["held"] and project["notice"] is None
        state = wait_idle(c, pid)
        assert state["project"]["notice"]["kind"] == "idle" and state["project"]["findings"] == 2


def test_a_resume_while_the_run_winds_down_goes_round_once_more(tmp_path):
    service = Service(tmp_path)
    pid = Engine(tmp_path, agents=demo.script).create_project(
        "toy", baseline=demo.EXAMPLE, contract=demo.CONTRACT, question=demo.QUESTION, budget=1)

    class Winding:
        _hold = True  # paused, and already past its last look at the queue
        runs = 0

        def resume(self, pid: int) -> bool:
            self._hold = False
            return True

        async def run(self, pid: int, restart: bool = True) -> None:
            self.runs += 1
            if self.runs == 1:
                assert service.resume(pid)
            await asyncio.sleep(0)

    fake = Winding()
    service.engines[pid] = fake  # type: ignore[assignment]

    async def go() -> None:
        assert service.start(pid)
        await service.tasks[pid]

    asyncio.run(go())
    assert fake.runs == 2


def test_demo_records_the_agent_it_ran_with(tmp_path, monkeypatch):
    """A scripted demo's home, served to the app, must keep using the script, never Claude."""
    from autoresearch import cli
    from autoresearch.db import Store

    async def no_run(self, pid):
        return None

    monkeypatch.setattr(Engine, "run", no_run)
    home = tmp_path / "demo"
    assert cli.main(["demo", "--home", str(home), "--no-doubt"]) == 0
    store = Store(home / "autoresearch.db")
    pid = store.projects()[0]["id"]
    assert store.project(pid)["agent"] == "scripted"
    assert Service(home).engine(pid).agents is demo.script


def test_a_stale_engine_json_does_not_block_serve(tmp_path):
    import subprocess
    import sys

    from autoresearch.server import INFO_FILE, running_engine

    def info(pid):
        (tmp_path / INFO_FILE).write_text(json.dumps({"port": 1, "token": "t", "pid": pid}))

    other = subprocess.Popen(["sleep", "60"])  # after a crash and a reboot, the old pid is some other program
    engine = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "autoresearch", "serve"])
    try:
        time.sleep(0.2)
        info(other.pid)
        assert running_engine(tmp_path) is None
        info(engine.pid)
        assert running_engine(tmp_path)["pid"] == engine.pid
        for pid in (0, "x", None):
            info(pid)
            assert running_engine(tmp_path) is None
    finally:
        other.kill()
        engine.kill()


def test_the_event_stream_notices_a_disconnect_right_away(tmp_path, monkeypatch):
    """Otherwise it waits for its next ping to find out, and so does the engine's shutdown (with the
    projects still running) while the app's socket is open."""
    from autoresearch import server

    monkeypatch.setattr(server, "PING_SECONDS", 300.0)
    service = Service(tmp_path)
    with TestClient(create_app(service, TOKEN)) as c:
        with c.websocket_connect("/api/events", headers=AUTH) as ws:
            assert ws.receive_json()["type"] == "hello"
            assert len(service.subscribers) == 1
            ws.close()
            deadline = time.monotonic() + 5
            while service.subscribers and time.monotonic() < deadline:
                time.sleep(0.05)
            assert not service.subscribers


def test_the_doubt_command_staffs_with_the_projects_own_agents(tmp_path, monkeypatch):
    """`autoresearch doubt` runs the whole queue. The toy script on a real project would park every idea."""
    from autoresearch import cli
    from autoresearch.agents import ScriptedAgent
    from autoresearch.claude_agent import ClaudeCodeAgent

    used = []

    async def record(self, pid):
        used.append(self.agents())  # constructing an agent runs nothing

    monkeypatch.setattr(Engine, "run", record)
    monkeypatch.setattr(Engine, "doubt", lambda self, pid, label, reason="Doubt": None)
    engine = Engine(tmp_path, agents=demo.script)
    real = engine.create_project("real", baseline=demo.EXAMPLE, contract=demo.CONTRACT, question="Q?", budget=1)
    toy = engine.create_project("toy", baseline=demo.EXAMPLE, contract=demo.CONTRACT, question="Q?", budget=1)
    engine.store.set_agent(real, "claude")
    engine.store.set_agent(toy, "scripted")
    assert cli.main(["doubt", "F1", "--home", str(tmp_path), "--project", "real"]) == 0
    assert cli.main(["doubt", "F1", "--home", str(tmp_path), "--project", "toy"]) == 0
    assert isinstance(used[0], ClaudeCodeAgent) and isinstance(used[1], ScriptedAgent)


def test_a_doubt_does_not_restart_agents_after_a_saturation_stop(tmp_path, monkeypatch):
    """No new agents start until the user asks a question or presses Run: a Doubt runs experiments only."""
    from autoresearch import engine as engine_module
    from autoresearch.agents import ScriptedAgent, ScriptedHypothesis, ScriptedQuestion
    from test_engine import CONFIG, CONTRACT, QUESTION, make_engine, set_value

    monkeypatch.setattr(engine_module, "SATURATED_AFTER", 2)
    baseline = tmp_path / "baseline"
    (baseline / ".autoresearch").mkdir(parents=True)
    (baseline / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "unused.py"]}')
    (baseline / "config.json").write_text(CONFIG)
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [
        ScriptedHypothesis("Setting a reduces loss", set_value("a", 1), relevance=1.0),
        *(ScriptedHypothesis(f"Setting noop to {i} reduces loss", set_value("noop", i), relevance=0.9 - i / 10)
          for i in range(1, 4)),
    ])])
    engine, backend = make_engine(tmp_path, agent, {"a": 0.2})
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=1)
    engine.store.set_agent(pid, "scripted")
    engine.store.close()
    monkeypatch.setattr(demo, "script", lambda: agent)  # what the service staffs "scripted" projects with
    service = Service(engine.home, backend=backend)
    with TestClient(create_app(service, TOKEN)) as c:
        assert c.post(f"/api/projects/{pid}/run", headers=AUTH).json() == {"started": True}
        state = wait_idle(c, pid)
        assert state["project"]["notice"]["kind"] == "saturated" and [q["label"] for q in state["queue"]] == ["H4"]

        assert c.post(f"/api/projects/{pid}/findings/F1/doubt", json={}, headers=AUTH).status_code == 200
        state = wait_idle(c, pid)
        assert [d["verdict"] for d in state["findings"][0]["doubts"]] == ["supported"]
        assert [q["label"] for q in state["queue"]] == ["H4"]  # still waiting: no agent started
        assert state["project"]["notice"]["kind"] == "saturated"

        assert c.post(f"/api/projects/{pid}/run", headers=AUTH).json() == {"started": True}
        state = wait_idle(c, pid)
        assert state["queue"] == [] and state["project"]["notice"]["kind"] == "idle"


def test_shutdown_is_prompt_while_the_app_listens_for_events(tmp_path):
    """A real `serve`: Stop Engine used to take up to 25 s (the ping interval) while the app's socket was open,
    and projects kept running meanwhile."""
    import subprocess
    import sys
    import urllib.request

    import websockets
    from websockets.sync.client import connect

    proc = subprocess.Popen([sys.executable, "-m", "autoresearch.cli", "serve", "--home", str(tmp_path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 60
        while True:
            assert proc.poll() is None and time.monotonic() < deadline, "the engine didn't start"
            try:
                info = json.loads((tmp_path / "engine.json").read_text())
                auth = {"Authorization": f"Bearer {info['token']}"}
                base = f"127.0.0.1:{info['port']}"
                urllib.request.urlopen(urllib.request.Request(f"http://{base}/api/health", headers=auth), timeout=2)
                break
            except (OSError, ValueError, KeyError):
                time.sleep(0.1)

        with connect(f"ws://{base}/api/events", additional_headers=auth) as ws:
            assert json.loads(ws.recv(timeout=10))["type"] == "hello"
            urllib.request.urlopen(urllib.request.Request(f"http://{base}/api/shutdown", data=b"", method="POST",
                                                          headers=auth), timeout=5)
            started = time.monotonic()
            with pytest.raises(websockets.ConnectionClosed):
                ws.recv(timeout=15)  # the engine closes the socket as it stops
            proc.wait(timeout=15)
            assert time.monotonic() - started < 5
        assert not (tmp_path / "engine.json").exists()
    finally:
        if proc.poll() is None:
            proc.kill()


def test_an_engine_shutdown_mid_run_leaves_a_notice_that_says_so(tmp_path):
    """Not the stale "work in progress will finish" from a pause the shutdown cut short."""
    service = Service(tmp_path)

    async def go() -> int:
        pid = service.create({"name": "toy", "example": "toy", "budget": 2})
        engine = service.engine(pid)
        staffed = asyncio.Event()
        engine.listeners.append(lambda event: staffed.set() if event["kind"] == "staffed" else None)
        await asyncio.wait_for(staffed.wait(), 120)
        engine.hold(pid)  # pausing, with Q1's agent still working
        await service.stop_all()
        return pid

    pid = asyncio.run(go())
    notice = views.project_summary(service.store, pid)["notice"]
    assert notice["kind"] == "held" and notice["message"].startswith("Stopped: the engine shut down."), notice


def test_dropping_a_queued_idea_parks_it(tmp_path):
    with TestClient(create_app(Service(tmp_path), TOKEN)) as c:
        pid = c.post("/api/projects", json={"name": "toy", "example": "toy", "budget": 1, "start": False},
                     headers=AUTH).json()["id"]
        assert c.post(f"/api/projects/{pid}/drop", json={"label": "Q1"}, headers=AUTH).json() == {"ok": True}
        state = c.get(f"/api/projects/{pid}", headers=AUTH).json()
        q1 = next(n for n in state["nodes"] if n["label"] == "Q1")
        assert (q1["status"], q1["reason"]) == ("parked", "dropped by you")
        assert not [n for n in state["queue"] if n["label"] == "Q1"]
        again = c.post(f"/api/projects/{pid}/drop", json={"label": "Q1"}, headers=AUTH)
        assert again.status_code == 400 and "isn't waiting in the queue" in again.json()["error"]
        assert c.post(f"/api/projects/{pid}/drop", json={"label": "H99"}, headers=AUTH).status_code == 400
