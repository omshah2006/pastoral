"""The platform's MCP server. Agent processes reach ``AgentTools`` through it.

Each agent phase gets a random bearer token bound to one node and one phase;
the token is revoked when the phase ends. ``tools/list`` shows only the tools
that phase allows, and ``tools/call`` checks again.

It implements the Streamable HTTP transport in its simplest form: JSON-RPC
over POST on ``/mcp``, one JSON response per request, and no server-initiated
stream (GET returns 405). The client's protocol version is echoed back; the
server uses only initialize, ping, tools/list and tools/call.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import logging
import secrets
import socket
from dataclasses import dataclass, field
from typing import Any, Callable

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import __version__
from .agents import AgentTools, ToolError
from .models import Phase
from .statemachine import tools_for

log = logging.getLogger("autoresearch.tools")

SERVER_NAME = "autoresearch"
LATEST_PROTOCOL = "2025-06-18"

_NUM01 = {"type": "number", "minimum": 0, "maximum": 1}
_LEVER = {"type": "string", "description": "The one setting, component or method this changes, in 1-4 words "
                                          "(e.g. 'learning rate', 'ridge strength', 'optimizer', 'data augmentation'). "
                                          "Ideas on the same lever share a record: each one tested without a win "
                                          "lowers the priority of the rest, and only 2 may wait at a time."}
_TYPE = {"type": "string", "enum": ["improvement", "explanation"],
         "description": "improvement: merging it changes the baseline code. explanation: a claim about why or whether something matters; recorded in the ledger only."}


@dataclass(frozen=True)
class ToolSpec:
    description: str
    properties: dict[str, Any]
    required: tuple[str, ...]
    call: Callable[[AgentTools, dict], Any]

    def schema(self) -> dict:
        return {"type": "object", "properties": self.properties, "required": list(self.required),
                "additionalProperties": False}


SPECS: dict[str, ToolSpec] = {
    "ledger": ToolSpec(
        "Everything the project knows so far: hypotheses with their status and verdicts, established findings, "
        "and literature claims. Validation results only.",
        {}, (), lambda t, a: t.ledger(),
    ),
    "record_claim": ToolSpec(
        "Record one atomic claim from the literature in the ledger, marked external. Only claims you can cite.",
        {"claim": {"type": "string"}, "setting": {"type": "string"}, "method": {"type": "string"},
         "effect": {"type": "string"}, "citation": {"type": "string"}},
        ("claim", "citation"), lambda t, a: t.record_claim(**a),
    ),
    "propose_hypothesis": ToolSpec(
        "Add one testable hypothesis to the queue. It must be a single intervention on the code or config that "
        "can be compared against the current baseline on a contract metric. To try several values of one setting, "
        "propose ONE hypothesis that sweeps them (\"tuning X over these values improves ...\"), not one per value. "
        "The scheduler orders the queue by relevance x decisiveness / est_cost, times the lever's track record.",
        {"claim": {"type": "string", "description": "One sentence: the change, and that it improves the metric by at "
                                                    "least the minimum effect. Phrase it this way even if you expect no "
                                                    "effect; the verdict tests exactly this claim. Don't name a baseline "
                                                    "version: it runs against main as it is when staffed."},
         "type": _TYPE, "relevance": _NUM01 | {"description": "How much the answer matters to the question."},
         "decisiveness": _NUM01 | {"description": "How cleanly one experiment would settle it."},
         "est_cost": {"type": "number", "minimum": 0, "description": "Estimated compute in GPU-hours (CPU-hours locally)."},
         "lever": _LEVER},
        ("claim", "type", "relevance", "decisiveness", "est_cost", "lever"), lambda t, a: t.propose_hypothesis(**a),
    ),
    "report_surprise": ToolSpec(
        "Report something unexpected in the results. It becomes a new queued hypothesis, never a finding.",
        {"observation": {"type": "string"},
         "claim": {"type": "string", "description": "A testable claim phrased like propose_hypothesis: the change "
                                                    "improves the metric by at least the minimum effect, with no "
                                                    "baseline version named."},
         "type": _TYPE,
         "relevance": _NUM01, "decisiveness": _NUM01, "est_cost": {"type": "number", "minimum": 0},
         "lever": _LEVER},
        ("observation", "claim", "type", "lever"), lambda t, a: t.report_surprise(**a),
    ),
    "propose_question": ToolSpec(
        "Open a follow-up research question (at most 2 per node). Another agent will propose hypotheses for it "
        "once the queue runs low.",
        {"question": {"type": "string"}, "relevance": _NUM01, "decisiveness": _NUM01},
        ("question",), lambda t, a: t.propose_question(**a),
    ),
    "lock_preregistration": ToolSpec(
        "Lock the pre-registration as the first commit on this hypothesis's branch. Call it before changing "
        "any code. min_effect and seeds may be stricter than the project contract, never looser; omit them "
        "to use the contract's values. It can only be called once. If the result lands inside your expected "
        "ranges, the platform writes the analysis and you won't be called again for this hypothesis.",
        {"claim": {"type": "string"}, "type": _TYPE,
         "metric": {"type": "string", "description": "One of the contract's metric names."},
         "min_effect": {"type": "number", "minimum": 0}, "seeds": {"type": "integer", "minimum": 2},
         "est_cost": {"type": "number", "minimum": 0},
         "prediction": {"type": "string", "description": "What you expect to observe, in words, before seeing anything."},
         "expected": {"type": "object", "description": "For EVERY contract metric, the change you expect "
                                                       "(changed minus baseline, in the metric's units) as [low, high]. "
                                                       "Negative means the metric goes down. Give honest ranges: too "
                                                       "narrow and every result surprises you; too wide and none does.",
                      "additionalProperties": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}},
         "sweep": {"type": "object", "description": "Optional. Test several settings at once: the platform writes "
                                                    "each condition into the JSON config file and runs it, picks the "
                                                    "best on validation, and judges and replicates that one alone. "
                                                    "Keys must already exist in the file (dots reach nested keys). "
                                                    "With a sweep, committing a code change is optional.",
                   "properties": {"file": {"type": "string", "description": "A JSON config file, e.g. config.json."},
                                  "conditions": {"type": "array", "minItems": 2, "maxItems": 12,
                                                 "items": {"type": "object"},
                                                 "description": "Each condition: {key: value, ...}, e.g. {\"lr\": 0.01}."}},
                   "required": ["file", "conditions"], "additionalProperties": False}},
        ("claim", "type", "metric", "prediction", "expected"), lambda t, a: t.lock_preregistration(**a),
    ),
    "smoke_test": ToolSpec(
        "Run the current working tree once on one seed to check that it runs. Reports only whether it ran and, "
        "if it failed, the end of the log. It never reports metrics.",
        {}, (), lambda t, a: t.smoke_test(),
    ),
    "commit": ToolSpec(
        "Commit every change in the working directory. Only committed code runs. Files under .autoresearch/ "
        "cannot be changed.",
        {"message": {"type": "string"}}, ("message",), lambda t, a: t.commit(**a),
    ),
    "get_results": ToolSpec(
        "This hypothesis's validation results: per-seed metric values for the change and the baseline, the "
        "verdict the platform computed, how each metric compared with your expected range, and for a sweep "
        "every setting's result.",
        {}, (), lambda t, a: t.get_results(),
    ),
    "write_analysis": ToolSpec(
        "Save your analysis of the results: what happened, whether it matched the prediction, and caveats.",
        {"text": {"type": "string"}}, ("text",), lambda t, a: t.write_analysis(**a),
    ),
}


def mcp_tools_for(phase: str) -> list[str]:
    """Tool names an agent in ``phase`` sees over MCP, in a stable order."""
    allowed = tools_for(phase)
    return [name for name in SPECS if name in allowed]


@dataclass
class _Session:
    tools: AgentTools
    calls: list[tuple[str, bool]] = field(default_factory=list)


class _QuietServer(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):  # the engine owns signal handling, not this embedded server
        yield


class ToolServer:
    def __init__(self, host: str = "127.0.0.1"):
        self.host = host
        self.port: int | None = None
        self._sessions: dict[str, _Session] = {}
        self._server: _QuietServer | None = None
        self._task: asyncio.Task | None = None
        self.app = Starlette(routes=[Route("/mcp", self._endpoint, methods=["GET", "POST", "DELETE"])])

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/mcp"

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.running:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind((self.host, 0))
        self.port = sock.getsockname()[1]
        config = uvicorn.Config(self.app, log_level="warning", lifespan="off", access_log=False)
        self._server = _QuietServer(config)
        self._task = asyncio.create_task(self._server.serve(sockets=[sock]))
        while not self._server.started:
            if self._task.done():
                self._task.result()  # surface the startup error
            await asyncio.sleep(0.01)

    async def stop(self) -> None:
        if self._server is not None and self._task is not None:
            self._server.should_exit = True
            await self._task
        self._server = self._task = None
        self._sessions.clear()

    def register(self, tools: AgentTools) -> str:
        token = secrets.token_urlsafe(32)
        self._sessions[token] = _Session(tools)
        return token

    def revoke(self, token: str) -> list[tuple[str, bool]]:
        session = self._sessions.pop(token, None)
        return session.calls if session else []

    # -- HTTP -----------------------------------------------------------------

    async def _endpoint(self, request: Request) -> Response:
        auth = request.headers.get("authorization", "")
        session = self._sessions.get(auth.removeprefix("Bearer ").strip()) if auth.startswith("Bearer ") else None
        if session is None:
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        if request.method == "GET":
            return Response(status_code=405)  # no server-initiated stream
        if request.method == "DELETE":
            return Response(status_code=200)
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JSONResponse(_error(None, -32700, "parse error"), status_code=400)
        batch = isinstance(body, list)
        replies = [r for r in [await self._dispatch(session, m) for m in (body if batch else [body])] if r is not None]
        if not replies:
            return Response(status_code=202)
        return JSONResponse(replies if batch else replies[0])

    async def _dispatch(self, session: _Session, msg: Any) -> dict | None:
        if not isinstance(msg, dict) or "method" not in msg:
            return None  # a response from the client; nothing to do
        if "id" not in msg:
            return None  # notification
        mid, method, params = msg["id"], msg["method"], msg.get("params") or {}
        if method == "initialize":
            return _result(mid, {
                "protocolVersion": params.get("protocolVersion") or LATEST_PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
                "instructions": "Research platform tools. Use only these to act on the project.",
            })
        if method == "ping":
            return _result(mid, {})
        if method == "tools/list":
            phase = session.tools.phase
            return _result(mid, {"tools": [
                {"name": n, "description": SPECS[n].description, "inputSchema": SPECS[n].schema()}
                for n in mcp_tools_for(phase)
            ]})
        if method == "tools/call":
            return _result(mid, await self._call(session, params.get("name"), params.get("arguments") or {}))
        return _error(mid, -32601, f"method not found: {method}")

    async def _call(self, session: _Session, name: Any, args: Any) -> dict:
        tools = session.tools
        if name not in SPECS or name not in mcp_tools_for(tools.phase):
            return _tool_error(session, str(name), f"{name} is not available in the {tools.phase} phase")
        spec = SPECS[name]
        if not isinstance(args, dict):
            return _tool_error(session, name, "arguments must be an object")
        unknown = set(args) - set(spec.properties)
        missing = [k for k in spec.required if k not in args]
        if unknown or missing:
            problems = ([f"unknown: {', '.join(sorted(unknown))}"] if unknown else []) + \
                       ([f"missing: {', '.join(missing)}"] if missing else [])
            return _tool_error(session, name, "invalid arguments (" + "; ".join(problems) + ")")
        try:
            value = spec.call(tools, args)
            if inspect.isawaitable(value):
                value = await value
        except ToolError as e:
            return _tool_error(session, name, str(e))
        except (TypeError, ValueError) as e:
            return _tool_error(session, name, f"invalid arguments: {e}")
        except Exception as e:  # the agent gets a message; the engine log gets the traceback
            log.exception("tool %s failed", name)
            return _tool_error(session, name, f"internal error: {e}")
        session.calls.append((name, True))
        text = value if isinstance(value, str) else json.dumps(value, indent=1, default=str)
        return {"content": [{"type": "text", "text": text if value is not None else "ok"}], "isError": False}


def _tool_error(session: _Session, name: str, message: str) -> dict:
    session.calls.append((name, False))
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _result(mid: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}
