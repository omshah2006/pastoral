"""Agents as headless Claude Code processes, on the user's own Claude login.

One Claude Code session per graph node. Each phase is one ``claude -p`` call;
the first creates the session and later phases resume it, so the agent keeps
its context from design through analysis.

Each process is boxed in:

* ``--restricted``: no Bash or other code-running tools, the user's settings
  files ignored, file tools confined to the working directory. WebSearch and
  WebFetch are named in ``--tools``, so every phase can read the web; files
  are downloaded by the engine (the ``download`` tool), never by the agent.
* ``--tools``: only the built-in file tools the phase allows (no Edit or
  Write outside Design).
* ``--strict-mcp-config``: only the platform's MCP server, with a token bound
  to this node and phase.
* ``--permission-prompts none``: anything not pre-allowed is denied.
* A scrubbed environment: no Anthropic API keys (so usage bills to the
  user's seat, not an API account), no cloud credentials, and none of the
  ``CLAUDE*`` variables of whatever process launched the engine.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import time
import uuid
from pathlib import Path
from typing import Sequence

from .agents import AgentTools, AgentUnavailable, Context, is_unavailable
from .models import Phase
from .prompts import SYSTEM_PROMPT, nudge, phase_message
from .toolserver import SERVER_NAME, mcp_tools_for

TOOL_TIMEOUT_MS = 30 * 60 * 1000  # one tool call (a smoke test, a Lean check) may take this long

DEFAULT_MODEL = "claude-opus-5-5"

PHASE_BUILTINS: dict[Phase, tuple[str, ...]] = {
    # Every agent can search the web and read pages: question agents to know the field before they map it or
    # propose, hypothesis agents to check prior work before a trial and to label a claim when they conclude.
    # --restricted drops WebFetch unless --tools names it. Files come in through the platform's `download` tool.
    Phase.MAP: ("Read", "Glob", "Grep", "WebSearch", "WebFetch"),
    Phase.HYPOTHESIZE: ("Read", "Glob", "Grep", "WebSearch", "WebFetch"),
    Phase.DESIGN: ("Read", "Edit", "Write", "Glob", "Grep", "WebSearch", "WebFetch"),
    Phase.ANALYZE: ("Read", "Glob", "Grep", "WebSearch", "WebFetch"),
    Phase.CONCLUDE: ("Read", "Glob", "Grep", "WebSearch", "WebFetch"),
    Phase.JUDGE: ("Read", "Glob", "Grep", "WebSearch", "WebFetch"),
}

KEEP = {"CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR"}  # a seat token on a VM; a custom config dir
DROP_PREFIXES = ("CLAUDE", "ANTHROPIC_", "AWS_", "GOOGLE_", "CLOUDSDK_", "GCLOUD_", "AZURE_")

# Errors that mean "try again later", not "this node failed".
UNAVAILABLE_MARKERS = ("failed to authenticate", "auth login", "not logged in")  # plus agents.UNAVAILABLE_MARKERS


class AgentError(RuntimeError):
    pass


def agent_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k in KEEP or not k.startswith(DROP_PREFIXES)}


# Design has no overall time limit: writing and debugging a real experiment or proof can take hours. Every phase is
# stopped if the agent goes quiet for 15 minutes: no output and no platform tool (a smoke test, a Lean check) running.
PHASE_TIMEOUT = 1800.0  # seconds, for every phase but design
IDLE_TIMEOUT = 15 * 60  # no output and no platform tool running for this long means it's stuck


def phase_limit(phase: Phase, timeout: float | None) -> float | None:
    return None if phase == Phase.DESIGN else timeout


async def supervise(proc, work: list, phase: Phase, *, total: float | None, idle: float,
                    activity: list[float], busy=lambda: False) -> None:
    """Wait for an agent process and its readers. Kill it after `total` seconds (if set), or after `idle` seconds
    without output (`activity[0]` is the time of the last line) while `busy()` (a platform tool running) is false."""
    async def watch() -> None:
        start = time.monotonic()
        while True:
            await asyncio.sleep(min(5.0, idle / 4, total / 4 if total else 5.0))
            now = time.monotonic()
            if busy():
                activity[0] = now
            if total is not None and now - start > total:
                raise AgentError(f"{phase} timed out after {total:g}s")
            if now - activity[0] > idle:
                raise AgentError(f"{phase} stalled: no output for {idle / 60:.0f} minutes")

    job = asyncio.ensure_future(asyncio.gather(*work, proc.wait()))
    watcher = asyncio.ensure_future(watch())
    try:
        await asyncio.wait({job, watcher}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        _kill(proc)
        job.cancel()
        watcher.cancel()
        raise
    if watcher.done() and not job.done():
        _kill(proc)
        await proc.wait()
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        watcher.result()  # raises the AgentError
    watcher.cancel()
    await asyncio.gather(watcher, return_exceptions=True)
    job.result()


class ClaudeCodeAgent:
    def __init__(self, *, command: Sequence[str] = ("claude",), model: str = DEFAULT_MODEL,
                 effort: str | None = None, timeout: float = PHASE_TIMEOUT, idle_timeout: float = IDLE_TIMEOUT):
        self.command = list(command)
        self.model = model
        self.effort = effort
        self.timeout = timeout  # every phase but design, which has none
        self.idle_timeout = idle_timeout
        self.session_id: str | None = None
        self.results: list[dict] = []  # one `result` event per claude call

    async def work(self, phase: Phase, ctx: Context, tools: AgentTools) -> None:
        if phase not in PHASE_BUILTINS:
            return  # SURVEY waits for literature tools (milestone 5)
        async with tools.serve() as (url, token):
            await self._call(phase, ctx, tools, url, token, phase_message(phase, ctx))
            follow_up = nudge(phase, tools.progress())
            if follow_up:
                await self._call(phase, ctx, tools, url, token, follow_up)

    def _argv(self, phase: Phase, prompt: str, mcp_config: Path) -> list[str]:
        builtins = list(PHASE_BUILTINS[phase])
        mcp = [f"mcp__{SERVER_NAME}__{name}" for name in mcp_tools_for(phase)]
        argv = [
            *self.command, "-p", prompt,
            "--output-format", "stream-json", "--verbose",
            "--model", self.model,
            "--restricted", "--strict-mcp-config", "--mcp-config", str(mcp_config),
            "--tools", ",".join(builtins),
            "--allowedTools", ",".join(builtins + mcp),
            "--permission-mode", "acceptEdits" if "Edit" in builtins else "dontAsk",
            "--permission-prompts", "none",
        ]
        if self.effort:
            argv += ["--effort", self.effort]
        if self.session_id is None:
            self.session_id = str(uuid.uuid4())
            argv += ["--session-id", self.session_id, "--append-system-prompt", SYSTEM_PROMPT]
        else:
            argv += ["--resume", self.session_id]
        return argv

    async def _call(self, phase: Phase, ctx: Context, tools: AgentTools, url: str, token: str, prompt: str) -> dict:
        if ctx.worktree is None or ctx.agent_dir is None:
            raise AgentError("the engine gave this agent no working directory")
        if shutil.which(self.command[0]) is None and not Path(self.command[0]).exists():
            raise AgentError(f"{self.command[0]!r} not found; install Claude Code and log in")

        config = ctx.agent_dir / f"mcp-{phase}.json"
        fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # holds the bearer token
        with os.fdopen(fd, "w") as fh:
            # Claude Code gives up on a tool call after 60 s by default; smoke tests and Lean checks take longer.
            json.dump({"mcpServers": {SERVER_NAME: {"type": "http", "url": url, "timeout": TOOL_TIMEOUT_MS,
                                                    "headers": {"Authorization": f"Bearer {token}"}}}}, fh)

        argv = self._argv(phase, prompt, config)
        tools.note_session(self.session_id)
        started = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            *argv, cwd=ctx.worktree, env=agent_env(), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=True, limit=32 * 1024 * 1024,
        )
        result: dict | None = None
        problem: str | None = None
        stderr = bytearray()
        activity = [time.monotonic()]

        async def read_stdout() -> None:
            nonlocal result, problem
            with open(ctx.agent_dir / f"{phase}.jsonl", "ab") as transcript:
                async for line in proc.stdout:
                    activity[0] = time.monotonic()
                    transcript.write(line)
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event.get("type") == "system" and event.get("subtype") == "init":
                        for server in event.get("mcp_servers") or []:
                            if server.get("name") == SERVER_NAME and server.get("status") == "failed":
                                problem = "the platform's MCP server failed to connect"
                                _kill(proc)
                    elif event.get("type") == "result":
                        result = event

        async def read_stderr() -> None:
            async for chunk in proc.stderr:
                stderr.extend(chunk)
                del stderr[:-8000]

        try:
            await supervise(proc, [read_stdout(), read_stderr()], phase, total=phase_limit(phase, self.timeout),
                            idle=self.idle_timeout, activity=activity, busy=lambda: getattr(tools, "busy", 0) > 0)
        finally:
            config.unlink(missing_ok=True)

        if problem:
            raise AgentError(problem)
        text = (result or {}).get("result") or ""
        if result is None or result.get("is_error") or proc.returncode != 0:
            detail = text or bytes(stderr[-1000:]).decode(errors="replace").strip() or f"exit code {proc.returncode}"
            if is_unavailable(detail, UNAVAILABLE_MARKERS):
                raise AgentUnavailable(f"Claude is unavailable: {detail}")
            raise AgentError(f"claude failed during {phase}: {detail}")
        self.results.append(result)
        tools._emit("agent", f"{ctx.node} {phase}: {result.get('num_turns', '?')} turns in "
                    f"{time.monotonic() - started:.0f}s. {text.strip()[:300]}",
                    {"phase": str(phase), "session_id": self.session_id, "num_turns": result.get("num_turns"),
                     "duration_ms": result.get("duration_ms"), "cost_usd": result.get("total_cost_usd"),
                     "usage": result.get("usage")})
        return result


def _kill(proc: asyncio.subprocess.Process) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
