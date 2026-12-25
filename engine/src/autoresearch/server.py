"""The engine as a local service for the Mac app.

``autoresearch serve`` listens on 127.0.0.1 only, with a random bearer token.
It writes ``{port, token, pid}`` to ``<home>/engine.json`` (mode 0600), which
is how the app finds and authenticates to it. Projects run in the background
until their queue is empty or they are paused.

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
import secrets
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Any, Awaitable, Callable

import anyio
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

from . import demo, views
from .agents import ToolError
from .claude_agent import DEFAULT_MODEL, ClaudeCodeAgent
from .contract import contract_from, whole
from .db import Store
from .engine import Engine, EngineError
from . import cloud, cloud_setup, limits, literature, providers
from .cli_agents import PROVIDERS, make_agent
from .jobs import JobBackend, LocalBackend
from .lead import MAX_BUDGET, NAME_RE, Busy, ClaudeLead, Lead, Leads, brief_of, contract_of, missing, write_skeleton

log = logging.getLogger("autoresearch.server")

DEFAULT_HOME = Path("~/Library/Application Support/Autoresearch").expanduser()
INFO_FILE = "engine.json"
PING_SECONDS = 25.0
MAX_RANK = 10**9  # manual queue positions; SQLite and the app's Int both hold this comfortably
MAX_ID = 2**63 - 1  # SQLite's largest integer


class Service:
    """Owns the projects' engines and their background runs. One Engine per project."""

    def __init__(self, home: Path | str, *, model: str = DEFAULT_MODEL, backend: JobBackend | None = None,
                 lead: Callable[[], Lead] | None = None):
        self.home = Path(home).expanduser().resolve()
        self.home.mkdir(parents=True, exist_ok=True)
        # Created on the caller's thread, used on the event loop's; only one thread uses it at a time.
        self.store = Store(self.home / "autoresearch.db", check_same_thread=False)
        self.model = model
        # One backend for every project: this Mac's runs share its cores, and cloud runs share the limits.
        self.cloud = cloud.CloudBackend(self.home)
        self.backend = backend or cloud.RoutingBackend(LocalBackend(self.home / "runs"), self.cloud)
        self.cloud_setup: asyncio.Task | None = None
        self.gate = limits.AgentGate(self.home)  # the cap on agents across all projects
        self.engines: dict[int, Engine] = {}
        self.tasks: dict[int, asyncio.Task] = {}
        self.rerun: set[int] = set()  # projects asked to start while a run was still going
        self.subscribers: set[asyncio.Queue] = set()
        self.on_shutdown: Callable[[], None] | None = None
        self.leads = Leads(self.home, self.store, lead=lead or (lambda: ClaudeLead(model=model)), publish=self.publish,
                           engine_for=self.engine, is_running=self.running, kick=self.start)

    # -- engines and runs --------------------------------------------------

    def engine(self, pid: int) -> Engine:
        if pid not in self.engines:
            agent = self.store.project(pid)["agent"]
            factory = demo.script if agent == "scripted" else (lambda pid=pid: self.agent_for(pid))
            engine = Engine(self.home, agents=factory, backend=self.backend, tournament=agent != "scripted")
            self.gate.add(engine)
            engine.listeners.append(lambda event, pid=pid: self.publish({"type": "event", "project": pid,
                                                                         "event": event}))
            self.engines[pid] = engine
        return self.engines[pid]

    def agent_for(self, pid: int):
        """A fresh agent for one node, on the project's provider (read each time, so a switch applies at once)."""
        provider = self.store.project(pid)["agent"]
        if provider == "claude":
            return ClaudeCodeAgent(model=self.model)
        return make_agent(provider, data=self.home, settings=providers.load_settings(self.home).get(provider))

    def set_provider(self, pid: int, provider: str) -> None:
        if provider not in PROVIDERS:
            raise ValueError(f"agent must be one of: {', '.join(PROVIDERS)}")
        if self.store.project(pid)["agent"] == "scripted":
            raise ValueError("the toy demo runs on its script")
        self.store.set_agent(pid, provider)

    def running(self, pid: int) -> bool:
        task = self.tasks.get(pid)
        return task is not None and not task.done()

    def held(self, pid: int) -> bool:
        engine = self.engines.get(pid)
        return bool(engine and engine._hold and self.running(pid))

    def start(self, pid: int, *, restart: bool = True, agents: bool = True) -> bool:
        """Run the project in the background. False if it is already running.

        ``restart=False`` is for a Doubt: its retest needs no agents, so it doesn't lift a saturation stop.
        """
        self.store.project(pid)  # raises for unknown projects
        if self.running(pid):
            # The run may already be past its last look at the queue (it's shutting down), so new
            # work like a Doubt could sit there unnoticed. Go round once more when it ends.
            self.rerun.add(pid)
            return False
        engine = self.engine(pid)
        self.tasks[pid] = asyncio.create_task(self._run(pid, engine, restart, agents), name=f"project-{pid}")
        self.publish_status(pid, running=True)
        return True

    async def _run(self, pid: int, engine: Engine, restart: bool = True, agents: bool = True) -> None:
        try:
            while True:
                self.rerun.discard(pid)
                await (engine.run(pid, restart=restart) if agents else engine.run(pid, restart=restart, agents=False))
                restart = False  # Run and Ask lift a stop themselves (resume, ask); a Doubt shouldn't
                if pid not in self.rerun or engine._hold:  # a pause stays a pause
                    break
        except asyncio.CancelledError:  # the engine is shutting down (stop_all)
            # Close the run in the log, or its last notice ("work in progress will finish") goes stale.
            engine.emit(pid, None, "held", "Stopped: the engine shut down. Work in progress goes back in the "
                                           "queue on the next run. Press Run to continue.")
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
        await self.leads.stop()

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
        budget = whole(body.get("budget"), "budget", 1, MAX_BUDGET)
        if body.get("example") == "toy":
            baseline, contract = demo.EXAMPLE, demo.CONTRACT
            question = str(body.get("question") or demo.QUESTION)
            agent = body.get("agent") or "scripted"
        else:
            raw = str(body.get("baseline") or "").strip()
            baseline = Path(raw).expanduser()
            if not raw or not baseline.is_absolute():  # never the engine's own working directory
                raise ValueError("choose the baseline folder (an absolute path)")
            if not baseline.is_dir():
                raise ValueError(f"baseline folder not found: {baseline}")
            contract = contract_from(body.get("contract") or {})
            question = str(body.get("question") or "").strip()
            agent = body.get("agent") or "claude"  # the scripted agent only knows the toy project
            if agent == "scripted":
                raise ValueError("the scripted agent only runs the toy example")
        heldout = None
        if body.get("heldout"):
            heldout = Path(str(body["heldout"]).strip()).expanduser()
            if not heldout.is_absolute():
                raise ValueError("choose the held-back folder (an absolute path)")
        if agent not in (*PROVIDERS, "scripted"):
            raise ValueError(f"agent must be one of: {', '.join(PROVIDERS)}")
        if not question:
            raise ValueError("a root question is required")
        creator = Engine(self.home, agents=demo.script, backend=self.backend)
        try:
            pid = creator.create_project(name, baseline=baseline, contract=contract, question=question, budget=budget,
                                         heldout=heldout)
        finally:
            creator.store.close()
        self.store.set_agent(pid, agent)
        if body.get("start", True):
            self.start(pid)
        return pid

    def start_draft(self, draft_id: int, *, run: bool = True, agent: str = "claude") -> int:
        """Start: turn a draft's brief into a project. The standard of evidence locks; the directions become the
        research map; sources with notes go into the ledger as external claims."""
        row = self.store.draft(draft_id)
        if row["project_id"]:
            raise ValueError("this conversation has already started its project")
        if self.leads.busy(draft_id):
            raise Busy("the lead is still replying; Start once it has finished")
        if agent not in PROVIDERS:
            raise ValueError(f"agent must be one of: {', '.join(PROVIDERS)}")
        brief = brief_of(row)
        problems = missing(brief)
        if problems:
            raise ValueError("Start needs " + "; ".join(problems))
        if brief["baseline"]:
            baseline = Path(brief["baseline"])
        else:
            baseline = self.home / "drafts" / str(draft_id) / "skeleton"
            shutil.rmtree(baseline, ignore_errors=True)
            write_skeleton(baseline, brief)
        creator = Engine(self.home, agents=demo.script, backend=self.backend)
        try:
            pid = creator.create_project(brief["name"], baseline=baseline, contract=contract_of(brief),
                                         question=brief["question"], budget=brief["budget"],
                                         directions=[(d["name"], d["description"]) for d in brief["directions"]],
                                         heldout=brief["heldout"])
            for source in brief["sources"]:
                if source["note"]:
                    citation = source["title"] + (f" ({source['url']})" if source["url"] else "")
                    creator.store.insert_claim(pid, None, "external", source["note"], citation=citation)
        finally:
            creator.store.close()
        self.store.set_agent(pid, agent)
        self.store.update_draft(draft_id, project_id=pid)
        self.leads.note(draft_id, f"Started {brief['name']}. Its standard of evidence is now locked, and its "
                                  f"{len(brief['directions']) or 'first'} direction"
                                  f"{'s are' if len(brief['directions']) != 1 else ' is'} on the research map.",
                        {"project": pid})
        if run:
            self.start(pid)
        return pid

    def resume(self, pid: int) -> bool:
        """Run, pressed while the project is still running: lift a pause or a saturation stop right away.
        True if one was lifted."""
        if not self.running(pid):
            return False
        self.rerun.add(pid)  # the run may already be past its last look at the queue
        if not self.engines[pid].resume(pid):
            return False
        self.publish_status(pid, running=True)
        return True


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
            except Busy as e:
                return JSONResponse({"error": str(e)}, status_code=409)
            except (EngineError, ToolError, ValueError, TypeError) as e:
                return JSONResponse({"error": str(e)}, status_code=400)
            except Exception as e:  # the traceback goes to the log, never to the client
                log.exception("%s %s failed", request.method, request.url.path)
                return JSONResponse({"error": f"The engine hit an internal error ({type(e).__name__}). "
                                              f"Its log has the details."}, status_code=500)
        return handle

    async def body_of(request: Request) -> dict:
        if not (await request.body()):
            return {}
        try:
            body = await request.json()
        except (json.JSONDecodeError, RecursionError):  # RecursionError: absurdly deep nesting
            raise ValueError("body must be JSON") from None
        if not isinstance(body, dict):
            raise ValueError("body must be a JSON object")
        return body

    def pid_of(request: Request) -> int:
        pid = int(request.path_params["pid"])
        if pid > MAX_ID:  # SQLite can't even look it up
            raise KeyError(f"no project {pid}")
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
        if service.running(pid):  # e.g. Run after Pause, while work in progress is still finishing
            return {"started": service.resume(pid)}
        return {"started": service.start(pid)}

    async def pause(request: Request) -> dict:
        pid = pid_of(request)
        if service.running(pid):
            service.engine(pid).hold(pid)
            service.publish_status(pid, running=True)
        return {"held": service.held(pid)}

    async def budget(request: Request) -> dict:
        pid = pid_of(request)
        value = whole((await body_of(request)).get("budget"), "budget", 1, MAX_BUDGET)
        service.engine(pid).set_budget(pid, value)  # a running project staffs up (or winds down) right away
        service.publish({"type": "status", "project": pid, "running": service.running(pid),
                         "held": service.held(pid)})
        return {"budget": value}

    async def ask(request: Request) -> dict:
        pid = pid_of(request)
        body = await body_of(request)
        parent = body.get("parent") or None
        if parent is not None and not isinstance(parent, str):
            raise ValueError("parent must be a node label, like Q1 or H3")
        label = service.engine(pid).ask(pid, str(body.get("question") or ""), parent)
        service.start(pid)
        return {"label": label}

    async def doubt(request: Request) -> dict:
        pid = pid_of(request)
        body = await body_of(request)
        service.engine(pid).doubt(pid, request.path_params["label"], str(body.get("reason") or "Doubt"))
        service.start(pid, restart=False)  # a retest, not a request for more agents
        return {"queued": True}

    async def reopen(request: Request) -> dict:
        pid = pid_of(request)
        service.engine(pid).reopen(pid, request.path_params["label"])
        service.start(pid, restart=False, agents=False)  # merge it; a paused project stays paused
        return {"queued": True}

    async def agents_status(request: Request) -> dict:
        return await anyio.to_thread.run_sync(providers.status, service.home)

    async def agents_settings(request: Request) -> dict:
        provider = request.path_params["provider"]
        await anyio.to_thread.run_sync(providers.save_settings, service.home, provider, await body_of(request))
        return await anyio.to_thread.run_sync(providers.status, service.home)

    async def agents_sign_in(request: Request) -> dict:
        provider = request.path_params["provider"]
        return await anyio.to_thread.run_sync(providers.sign_in, service.home, provider)

    async def project_agent(request: Request) -> dict:
        pid = pid_of(request)
        service.set_provider(pid, str((await body_of(request)).get("agent") or ""))
        return views.project_summary(service.store, pid, running=service.running(pid))

    async def literature_settings(request: Request) -> dict:
        if request.method == "POST":
            body = await body_of(request)
            key = body.get("semantic_scholar_key")
            if key is not None and not isinstance(key, str):
                raise ValueError("semantic_scholar_key must be a string")
            literature.save_key(service.home, key or None)
        return {"semantic_scholar": literature.load_key(service.home) is not None}

    async def rank(request: Request) -> dict:
        pid = pid_of(request)
        body = await body_of(request)
        r = body.get("rank")
        r = None if r is None else whole(r, "rank", -MAX_RANK, MAX_RANK)
        service.engine(pid).set_rank(pid, str(body.get("label") or ""), r)
        service.publish({"type": "status", "project": pid, "running": service.running(pid),
                         "held": service.held(pid)})
        return {"ok": True}

    async def drop(request: Request) -> dict:
        pid = pid_of(request)
        body = await body_of(request)
        service.engine(pid).drop_idea(pid, str(body.get("label") or ""))
        service.publish({"type": "status", "project": pid, "running": service.running(pid),
                         "held": service.held(pid)})
        return {"ok": True}

    async def directions(request: Request) -> dict:
        pid = pid_of(request)
        body = await body_of(request)
        d = service.engine(pid).add_direction(pid, str(body.get("name") or ""), str(body.get("description") or ""),
                                              origin="user")
        service.start(pid)
        return {"label": d.label}

    async def retire(request: Request) -> dict:
        pid = pid_of(request)
        body = await body_of(request)
        d = service.engine(pid).retire_direction(pid, request.path_params["label"],
                                                 str(body.get("reason") or "retired by you"))
        return {"label": d.label}

    # -- drafts: the lead's conversation before (and after) Start --------------------------

    def did_of(request: Request) -> int:
        did = int(request.path_params["did"])
        if did > MAX_ID:
            raise KeyError(f"no draft {did}")
        service.store.draft(did)
        return did

    async def drafts(request: Request) -> list[dict]:
        return service.leads.drafts()

    async def new_draft(request: Request) -> dict:
        text = (await body_of(request)).get("text")
        if text is not None and not isinstance(text, str):
            raise ValueError("text must be a string")
        return service.leads.view(service.leads.create(text))

    async def draft(request: Request) -> dict:
        return service.leads.view(did_of(request))

    async def delete_draft(request: Request) -> dict:
        service.leads.delete(did_of(request))
        return {"deleted": True}

    async def message(request: Request) -> dict:
        did = did_of(request)
        return service.leads.send(did, (await body_of(request)).get("text") or "")

    async def edit_brief(request: Request) -> dict:
        did = did_of(request)
        service.leads.edit(did, await body_of(request), by="user")
        return service.leads.view(did)

    async def start_draft(request: Request) -> dict:
        did = did_of(request)
        body = await body_of(request)
        pid = service.start_draft(did, run=bool(body.get("run", True)), agent=str(body.get("agent") or "claude"))
        return views.project_summary(service.store, pid, running=service.running(pid))

    async def chat(request: Request) -> dict:
        return service.leads.view(service.leads.for_project(pid_of(request)))

    async def chat_message(request: Request) -> dict:
        did = service.leads.for_project(pid_of(request))
        return service.leads.send(did, (await body_of(request)).get("text") or "")

    # -- cloud compute ---------------------------------------------------------------------

    def cloud_view() -> dict:
        settings = cloud.CloudSettings.load(service.home)
        busy = service.cloud_setup is not None and not service.cloud_setup.done()
        return {"settings": settings.to_dict(), "status": service.cloud.status(), "setting_up": busy}

    async def cloud_get(request: Request) -> dict:
        return cloud_view()

    async def cloud_update(request: Request) -> dict:
        body = await body_of(request)
        current = cloud.CloudSettings.load(service.home)
        cloud.validate(body, current).save(service.home)
        service.cloud.poke()  # a higher cap or more machines lets waiting runs go
        view = cloud_view()
        service.publish({"type": "cloud", **view})
        return view

    def usage_view() -> dict:
        lim = limits.Limits.load(service.home)
        return {"max_agents": lim.max_agents, "agents_working": service.gate.working(),
                **limits.agent_usage_today(service.store)}

    async def usage_get(request: Request) -> dict:
        return usage_view()

    async def usage_update(request: Request) -> dict:
        body = await body_of(request)
        limits.validate(body, limits.Limits.load(service.home)).save(service.home)
        service.gate.changed()  # a higher cap lets waiting projects start agents now
        view = usage_view()
        service.publish({"type": "usage", **view})
        return view

    async def cloud_account(request: Request) -> dict:
        region = cloud.CloudSettings.load(service.home).region
        return await asyncio.to_thread(cloud_setup.account_info, region)

    async def cloud_sign_in(request: Request) -> dict:
        cloud_setup.sign_in()
        return {"started": True}

    async def cloud_run_setup(request: Request) -> dict:
        if service.cloud_setup is not None and not service.cloud_setup.done():
            raise ValueError("setup is already running")

        def say(line: str) -> None:
            service.publish({"type": "cloud_setup", "line": line})

        body = await body_of(request)
        create = bool(body.get("create_project"))
        billing = body.get("billing_account") or None
        if billing is not None and not isinstance(billing, str):
            raise ValueError("billing_account must be an ID string")
        if not create and not cloud.CloudSettings.load(service.home).project:
            raise ValueError("choose a project, or create a new one")

        async def go() -> None:
            try:
                await cloud_setup.run_setup(service.home, say=say, backend=service.cloud, create_project=create,
                                            billing_account=billing)
                say("Setup finished. Turn on cloud runs to use it.")
            except Exception as e:
                log.warning("cloud setup failed: %s", e)
                say(f"Setup failed: {e}")
            finally:
                service.publish({"type": "cloud", **cloud_view()})

        service.cloud_setup = asyncio.create_task(go(), name="cloud-setup")
        return cloud_view() | {"setting_up": True}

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

        async def push() -> None:
            await ws.send_json({"type": "hello", "running": [pid for pid in service.tasks if service.running(pid)]})
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), PING_SECONDS)
                except TimeoutError:
                    message = {"type": "ping"}
                await ws.send_json(message)

        async def listen() -> None:
            # The app sends nothing, but listening is how a disconnect (or the server shutting down) is
            # noticed right away. Otherwise it waits for the next send, and shutdown waits with it.
            while (await ws.receive())["type"] != "websocket.disconnect":
                pass

        try:
            async with anyio.create_task_group() as tg:
                async def until_either_ends(fn: Callable[[], Awaitable[None]]) -> None:
                    try:
                        await fn()
                    except (WebSocketDisconnect, RuntimeError, OSError):
                        pass  # the app went away
                    finally:
                        tg.cancel_scope.cancel()

                tg.start_soon(until_either_ends, push)
                tg.start_soon(until_either_ends, listen)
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
        Route("/api/projects/{pid:int}/drop", endpoint(drop), methods=["POST"]),
        Route("/api/projects/{pid:int}/findings/{label}/doubt", endpoint(doubt), methods=["POST"]),
        Route("/api/projects/{pid:int}/nodes/{label}/reopen", endpoint(reopen), methods=["POST"]),
        Route("/api/literature", endpoint(literature_settings), methods=["GET", "POST"]),
        Route("/api/agents", endpoint(agents_status), methods=["GET"]),
        Route("/api/agents/{provider}", endpoint(agents_settings), methods=["POST"]),
        Route("/api/agents/{provider}/signin", endpoint(agents_sign_in), methods=["POST"]),
        Route("/api/projects/{pid:int}/agent", endpoint(project_agent), methods=["POST"]),
        Route("/api/projects/{pid:int}/directions", endpoint(directions), methods=["POST"]),
        Route("/api/projects/{pid:int}/directions/{label}/retire", endpoint(retire), methods=["POST"]),
        Route("/api/projects/{pid:int}/chat", endpoint(chat), methods=["GET"]),
        Route("/api/projects/{pid:int}/chat", endpoint(chat_message), methods=["POST"]),
        Route("/api/drafts", endpoint(drafts), methods=["GET"]),
        Route("/api/drafts", endpoint(new_draft), methods=["POST"]),
        Route("/api/drafts/{did:int}", endpoint(draft), methods=["GET"]),
        Route("/api/drafts/{did:int}", endpoint(delete_draft), methods=["DELETE"]),
        Route("/api/drafts/{did:int}/messages", endpoint(message), methods=["POST"]),
        Route("/api/drafts/{did:int}/brief", endpoint(edit_brief), methods=["POST"]),
        Route("/api/drafts/{did:int}/start", endpoint(start_draft), methods=["POST"]),
        Route("/api/cloud", endpoint(cloud_get), methods=["GET"]),
        Route("/api/cloud", endpoint(cloud_update), methods=["POST"]),
        Route("/api/cloud/setup", endpoint(cloud_run_setup), methods=["POST"]),
        Route("/api/cloud/account", endpoint(cloud_account), methods=["GET"]),
        Route("/api/cloud/signin", endpoint(cloud_sign_in), methods=["POST"]),
        Route("/api/usage", endpoint(usage_get), methods=["GET"]),
        Route("/api/usage", endpoint(usage_update), methods=["POST"]),
        Route("/api/shutdown", endpoint(shutdown), methods=["POST"]),
        WebSocketRoute("/api/events", events),
    ]
    return Starlette(routes=routes, lifespan=lifespan)


# --------------------------------------------------------------------- serve


def _alive(pid: int) -> bool:
    if pid <= 0:  # os.kill(0, 0) would "find" our own process group
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _is_engine(pid: int) -> bool:
    """Whether ``pid`` is a live ``autoresearch serve``.

    engine.json outlives an engine that was killed or crashed, and after a reboot its pid can belong
    to some other program. That must not stop the engine from starting.
    """
    if not _alive(pid):
        return False
    try:
        command = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True,
                                 timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return True  # can't tell: better to refuse than to run two engines on one home
    return "autoresearch" in command and "serve" in command


def read_info(home: Path) -> dict | None:
    try:
        return json.loads((home / INFO_FILE).read_text())
    except (OSError, ValueError):
        return None


def running_engine(home: Path) -> dict | None:
    """What engine.json says, if the engine it names is still running (and isn't this process)."""
    info = read_info(home)
    if not isinstance(info, dict):
        return None
    try:
        pid = int(info.get("pid") or 0)
    except (TypeError, ValueError):
        return None
    if pid == os.getpid() or not _is_engine(pid):
        return None
    return info


def serve(home: Path | str = DEFAULT_HOME, *, port: int = 0, model: str = DEFAULT_MODEL) -> int:
    home = Path(home).expanduser().resolve()
    home.mkdir(parents=True, exist_ok=True)
    info = running_engine(home)
    if info:
        print(f"An engine is already running for {home} (pid {info['pid']}, port {info.get('port')}).")
        return 1

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    port = sock.getsockname()[1]
    token = secrets.token_urlsafe(32)

    service = Service(home, model=model)
    server = uvicorn.Server(uvicorn.Config(create_app(service, token), log_level="warning", ws_ping_interval=None,
                                           timeout_graceful_shutdown=5))  # a backstop: nothing should take this long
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
