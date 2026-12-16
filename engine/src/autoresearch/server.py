"""The engine as a local service for the Mac app.

``autoresearch serve`` listens on 127.0.0.1 only, with a random bearer token.
It writes ``{port, token, pid}`` to ``<home>/engine.json`` (mode 0600), which
is how the app finds and authenticates to it. Projects run in the background
until they go idle, run out of budget, or are paused.

REST endpoints return snapshots and take commands. A WebSocket at
``/api/events`` pushes every engine event as it happens, plus a ``status``
message when a project starts or stops running.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import re
import secrets
import socket
from pathlib import Path
from typing import Any, Awaitable, Callable

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import demo, views
from .agents import ToolError
from .claude_agent import DEFAULT_MODEL, ClaudeCodeAgent
from .contract import Contract, Guardrail, Metric
from .db import Store
from .engine import Engine, EngineError
from .jobs import JobBackend

log = logging.getLogger("autoresearch.server")

DEFAULT_HOME = Path("~/Library/Application Support/Autoresearch").expanduser()
INFO_FILE = "engine.json"
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
PING_SECONDS = 25.0


class Service:
    """Owns the projects' engines and their background runs. One Engine per project."""

    def __init__(self, home: Path | str, *, model: str = DEFAULT_MODEL, backend: JobBackend | None = None,
                 max_parallel: int = 4):
        self.home = Path(home).expanduser().resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        # Created on the caller's thread, used on the event loop's; only one thread uses it at a time.
        self.store = Store(self.home / "autoresearch.db", check_same_thread=False)
        self.model = model
        self.backend = backend
        self.max_parallel = max_parallel
        self.engines: dict[int, Engine] = {}
        self.tasks: dict[int, asyncio.Task] = {}
        self.rerun: set[int] = set()  # projects asked to start while a run was still going
        self.subscribers: set[asyncio.Queue] = set()
        self.on_shutdown: Callable[[], None] | None = None

    # -- engines and runs --------------------------------------------------

    def engine(self, pid: int) -> Engine:
        if pid not in self.engines:
            agent = self.store.project(pid)["agent"]
            model = self.model
            factory = demo.script if agent == "scripted" else (lambda: ClaudeCodeAgent(model=model))
            engine = Engine(self.home, agents=factory, backend=self.backend, max_parallel=self.max_parallel)
            engine.listeners.append(lambda event, pid=pid: self.publish({"type": "event", "project": pid,
                                                                         "event": event}))
            self.engines[pid] = engine
        return self.engines[pid]

    def running(self, pid: int) -> bool:
        task = self.tasks.get(pid)
        return task is not None and not task.done()

    def held(self, pid: int) -> bool:
        engine = self.engines.get(pid)
        return bool(engine and engine._hold and self.running(pid))

    def start(self, pid: int) -> bool:
        """Run the project in the background. False if it is already running."""
        self.store.project(pid)  # raises for unknown projects
        if self.running(pid):
            # The run may already be past its last look at the queue (it's shutting down), so new
            # work like a Doubt could sit there unnoticed. Go round once more when it ends.
            self.rerun.add(pid)
            return False
        engine = self.engine(pid)
        self.tasks[pid] = asyncio.create_task(self._run(pid, engine), name=f"project-{pid}")
        self.publish_status(pid, running=True)
        return True

    async def _run(self, pid: int, engine: Engine) -> None:
        try:
            while True:
                self.rerun.discard(pid)
                await engine.run(pid)
                if pid not in self.rerun or engine._hold:  # a pause stays a pause
                    break
        except asyncio.CancelledError:
            raise
        except Exception as e:  # keep the service up; the event log says what happened
            log.exception("project %s stopped", pid)
            engine.emit(pid, None, "error", f"The engine stopped this project: {e}")
        finally:
            self.publish_status(pid, running=False)

    async def stop_all(self) -> None:
        tasks = [t for t in self.tasks.values() if not t.done()]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # -- live updates --------------------------------------------------------

    def publish(self, message: dict) -> None:
        message = views.clean(message)
        for q in list(self.subscribers):
            with contextlib.suppress(asyncio.QueueFull):  # a stalled client refreshes on its next message
                q.put_nowait(message)

    def publish_status(self, pid: int, *, running: bool) -> None:
        self.publish({"type": "status", "project": pid, "running": running, "held": self.held(pid) and running})

    # -- reads -------------------------------------------------------------------

    def summaries(self) -> list[dict]:
        return [views.clean(views.project_summary(self.store, row["id"], running=self.running(row["id"]),
                                                  held=self.held(row["id"])))
                for row in self.store.projects()]

    def state(self, pid: int) -> dict:
        return views.project_state(self.store, pid, running=self.running(pid), held=self.held(pid))

    # -- commands ----------------------------------------------------------------

    def create(self, body: dict) -> int:
        name = str(body.get("name") or "").strip()
        if not NAME_RE.fullmatch(name):
            raise ValueError("name must be 1-64 letters, digits, '.', '_' or '-', starting with a letter or digit")
        budget = int(body.get("budget") or 0)
        if budget < 1:
            raise ValueError("budget must be at least 1")
        if body.get("example") == "toy":
            baseline, contract = demo.EXAMPLE, demo.CONTRACT
            question = str(body.get("question") or demo.QUESTION)
            agent = body.get("agent") or "scripted"
        else:
            baseline = Path(str(body.get("baseline") or "")).expanduser()
            if not baseline.is_dir():
                raise ValueError(f"baseline folder not found: {baseline}")
            contract = contract_from(body.get("contract") or {})
            question = str(body.get("question") or "").strip()
            agent = "claude"  # the scripted agent only knows the toy project
        if agent not in ("claude", "scripted"):
            raise ValueError("agent must be 'claude' or 'scripted'")
        if not question:
            raise ValueError("a root question is required")
        creator = Engine(self.home, agents=demo.script, backend=self.backend)
        pid = creator.create_project(name, baseline=baseline, contract=contract, question=question, budget=budget)
        creator.store.close()
        self.store.set_agent(pid, agent)
        if body.get("start", True):
            self.start(pid)
        return pid


def contract_from(body: dict) -> Contract:
    """Build an evaluation contract from the setup form. The first metric is primary."""
    metrics = body.get("metrics") or []
    if not metrics:
        raise ValueError("the contract needs at least one metric")
    try:
        return Contract(
            metrics=tuple(Metric(str(m["name"]), str(m["direction"]), float(m["min_effect"]),
                                 str(m.get("description") or "")) for m in metrics),
            guardrails=tuple(Guardrail(str(g["metric"]), str(g["direction"]), float(g["max_regression"]))
                             for g in body.get("guardrails") or []),
        )
    except KeyError as e:
        raise ValueError(f"contract is missing {e}") from None


# ------------------------------------------------------------------------ app


def create_app(service: Service, token: str) -> Starlette:
    expected = f"Bearer {token}".encode()

    def authorized(headers) -> bool:
        return hmac.compare_digest(headers.get("authorization", "").encode(), expected)

    Handler = Callable[[Request], Awaitable[Any]]

    def endpoint(fn: Handler) -> Callable[[Request], Awaitable[JSONResponse]]:
        async def handle(request: Request) -> JSONResponse:
            if not authorized(request.headers):
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            try:
                return JSONResponse(views.clean(await fn(request)))
            except KeyError as e:
                return JSONResponse({"error": str(e).strip("'\"")}, status_code=404)
            except (EngineError, ToolError, ValueError, TypeError) as e:
                return JSONResponse({"error": str(e)}, status_code=400)
        return handle

    async def body_of(request: Request) -> dict:
        if not (await request.body()):
            return {}
        try:
            body = await request.json()
        except json.JSONDecodeError:
            raise ValueError("body must be JSON") from None
        if not isinstance(body, dict):
            raise ValueError("body must be a JSON object")
        return body

    def pid_of(request: Request) -> int:
        pid = int(request.path_params["pid"])
        service.store.project(pid)
        return pid

    async def health(request: Request) -> dict:
        return {"ok": True, "app": "autoresearch", "pid": os.getpid(), "home": str(service.home)}

    async def projects(request: Request) -> list[dict]:
        return service.summaries()

    async def create(request: Request) -> dict:
        pid = service.create(await body_of(request))
        return views.project_summary(service.store, pid, running=service.running(pid))

    async def state(request: Request) -> dict:
        return service.state(pid_of(request))

    async def node(request: Request) -> dict:
        return views.node_detail(service.store, pid_of(request), request.path_params["label"])

    async def transcript(request: Request) -> list[dict]:
        p = request.path_params
        return views.transcript(service.store, pid_of(request), p["label"], p["phase"])

    async def run(request: Request) -> dict:
        pid = pid_of(request)
        return {"started": service.start(pid)}

    async def pause(request: Request) -> dict:
        pid = pid_of(request)
        if service.running(pid):
            service.engine(pid).hold(pid)
            service.publish_status(pid, running=True)
        return {"held": service.held(pid)}

    async def budget(request: Request) -> dict:
        pid = pid_of(request)
        value = int((await body_of(request)).get("budget", -1))
        project = service.store.project(pid)
        if value < project["spent"]:
            raise ValueError(f"budget can't go below what is already spent ({project['spent']})")
        service.engine(pid).set_budget(pid, value)
        # Raising the budget means "keep going": resume an idle project, like Ask and Doubt do.
        started = value > project["budget"] and not service.running(pid) and service.start(pid)
        if not started:
            service.publish({"type": "status", "project": pid, "running": service.running(pid),
                             "held": service.held(pid)})
        return {"budget": value, "started": bool(started)}

    async def ask(request: Request) -> dict:
        pid = pid_of(request)
        body = await body_of(request)
        label = service.engine(pid).ask(pid, str(body.get("question") or ""), body.get("parent") or None)
        service.start(pid)
        return {"label": label}

    async def doubt(request: Request) -> dict:
        pid = pid_of(request)
        body = await body_of(request)
        service.engine(pid).doubt(pid, request.path_params["label"], str(body.get("reason") or "Doubt"))
        service.start(pid)
        return {"queued": True}

    async def rank(request: Request) -> dict:
        pid = pid_of(request)
        body = await body_of(request)
        r = body.get("rank")
        service.engine(pid).set_rank(pid, str(body.get("label") or ""), None if r is None else int(r))
        service.publish({"type": "status", "project": pid, "running": service.running(pid),
                         "held": service.held(pid)})
        return {"ok": True}

    async def shutdown(request: Request) -> dict:
        if service.on_shutdown:
            asyncio.get_running_loop().call_later(0.2, service.on_shutdown)
        return {"stopping": True}

    async def events(ws: WebSocket) -> None:
        if not authorized(ws.headers):
            await ws.close(code=1008)
            return
        await ws.accept()
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        service.subscribers.add(queue)
        try:
            await ws.send_json({"type": "hello", "running": [pid for pid in service.tasks if service.running(pid)]})
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), PING_SECONDS)
                except TimeoutError:
                    message = {"type": "ping"}
                await ws.send_json(message)
        except (WebSocketDisconnect, RuntimeError, OSError):
            pass
        finally:
            service.subscribers.discard(queue)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        yield
        await service.stop_all()  # agents are killed; their nodes are re-queued on the next run

    routes = [
        Route("/api/health", endpoint(health)),
        Route("/api/projects", endpoint(projects), methods=["GET"]),
        Route("/api/projects", endpoint(create), methods=["POST"]),
        Route("/api/projects/{pid:int}", endpoint(state)),
        Route("/api/projects/{pid:int}/nodes/{label}", endpoint(node)),
        Route("/api/projects/{pid:int}/nodes/{label}/transcripts/{phase}", endpoint(transcript)),
        Route("/api/projects/{pid:int}/run", endpoint(run), methods=["POST"]),
        Route("/api/projects/{pid:int}/pause", endpoint(pause), methods=["POST"]),
        Route("/api/projects/{pid:int}/budget", endpoint(budget), methods=["POST"]),
        Route("/api/projects/{pid:int}/ask", endpoint(ask), methods=["POST"]),
        Route("/api/projects/{pid:int}/rank", endpoint(rank), methods=["POST"]),
        Route("/api/projects/{pid:int}/findings/{label}/doubt", endpoint(doubt), methods=["POST"]),
        Route("/api/shutdown", endpoint(shutdown), methods=["POST"]),
        WebSocketRoute("/api/events", events),
    ]
    return Starlette(routes=routes, lifespan=lifespan)


# --------------------------------------------------------------------- serve


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_info(home: Path) -> dict | None:
    try:
        return json.loads((home / INFO_FILE).read_text())
    except (OSError, ValueError):
        return None


def serve(home: Path | str = DEFAULT_HOME, *, port: int = 0, model: str = DEFAULT_MODEL) -> int:
    home = Path(home).expanduser().resolve()
    home.mkdir(parents=True, exist_ok=True)
    info = read_info(home)
    if info and info.get("pid") != os.getpid() and _alive(int(info.get("pid", 0))):
        print(f"An engine is already running for {home} (pid {info['pid']}, port {info['port']}).")
        return 1

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    port = sock.getsockname()[1]
    token = secrets.token_urlsafe(32)

    service = Service(home, model=model)
    server = uvicorn.Server(uvicorn.Config(create_app(service, token), log_level="warning", ws_ping_interval=None))
    service.on_shutdown = lambda: setattr(server, "should_exit", True)

    path = home / INFO_FILE
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"port": port, "token": token, "pid": os.getpid(), "home": str(home)}, fh)
    print(f"Engine listening on 127.0.0.1:{port} (home {home})", flush=True)
    try:
        server.run(sockets=[sock])
    finally:
        current = read_info(home)
        if current and current.get("pid") == os.getpid():
            path.unlink(missing_ok=True)
    return 0
