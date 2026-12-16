"""Agents as headless Claude Code processes, on the user's own Claude login.

One Claude Code session per graph node. Each phase is one ``claude -p`` call;
the first creates the session and later phases resume it, so the agent keeps
its context from design through analysis.

Each process is boxed in:

* ``--restricted``: no Bash or other code-running tools, no WebFetch, the
  user's settings files ignored, file tools confined to the working directory.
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

from .agents import AgentTools, AgentUnavailable, Context
from .models import Phase
from .prompts import SYSTEM_PROMPT, nudge, phase_message
from .toolserver import SERVER_NAME, mcp_tools_for

DEFAULT_MODEL = "claude-opus-5-5"

PHASE_BUILTINS: dict[Phase, tuple[str, ...]] = {
    Phase.HYPOTHESIZE: ("Read", "Glob", "Grep"),
    Phase.DESIGN: ("Read", "Edit", "Write", "Glob", "Grep"),
    Phase.ANALYZE: ("Read", "Glob", "Grep"),
    Phase.CONCLUDE: ("Read", "Glob", "Grep"),
}

KEEP = {"CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR"}  # a seat token on a VM; a custom config dir
DROP_PREFIXES = ("CLAUDE", "ANTHROPIC_", "AWS_", "GOOGLE_", "CLOUDSDK_", "GCLOUD_", "AZURE_")

# Errors that mean "try again later", not "this node failed".
UNAVAILABLE_MARKERS = ("usage limit", "rate limit", "limit reached", "rate_limit", "quota",
                       "failed to authenticate", "auth login", "not logged in", "overloaded")


class AgentError(RuntimeError):
    pass


def agent_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k in KEEP or not k.startswith(DROP_PREFIXES)}


class ClaudeCodeAgent:
    def __init__(self, *, command: Sequence[str] = ("claude",), model: str = DEFAULT_MODEL,
                 effort: str | None = None, timeout: float = 1800.0):
        self.command = list(command)
        self.model = model
        self.effort = effort
        self.timeout = timeout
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
            json.dump({"mcpServers": {SERVER_NAME: {"type": "http", "url": url,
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

        async def read_stdout() -> None:
            nonlocal result, problem
            with open(ctx.agent_dir / f"{phase}.jsonl", "ab") as transcript:
                async for line in proc.stdout:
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
            await asyncio.wait_for(asyncio.gather(read_stdout(), read_stderr(), proc.wait()), self.timeout)
        except TimeoutError:
            _kill(proc)
            await proc.wait()
            raise AgentError(f"{phase} timed out after {self.timeout:g}s") from None
        except asyncio.CancelledError:
            _kill(proc)  # the engine is stopping; don't leave the agent running
            raise
        finally:
            config.unlink(missing_ok=True)

        if problem:
            raise AgentError(problem)
        text = (result or {}).get("result") or ""
        if result is None or result.get("is_error") or proc.returncode != 0:
            detail = text or bytes(stderr[-1000:]).decode(errors="replace").strip() or f"exit code {proc.returncode}"
            if any(m in detail.lower() for m in UNAVAILABLE_MARKERS):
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
