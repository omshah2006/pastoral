"""Agents on other providers' command-line tools: ChatGPT through the Codex CLI and Gemini through the Gemini CLI.

A project uses one provider for all its research agents (``projects.agent``: claude, codex or gemini). Each agent
works exactly like a Claude Code agent: one session per graph node, one call per phase, the platform's tools over
MCP with a token bound to the node and phase, and a nudge when a phase ends without doing its job. Usage bills to
the user's own sign-in (a ChatGPT Plus/Pro/Team/Enterprise seat, a Google account or Workspace).

Neither CLI can be locked down the way ``claude --restricted`` can: Codex always has a shell, and Gemini's tool
rules are advisory settings. So each call runs inside the macOS sandbox (``sandbox-exec``), which the agent can't
leave:

* no reads of the engine's data folder (keys, cloud settings, other projects) except this node's working tree
  and agent folder, and none of the usual credential folders (gcloud, AWS, SSH, Claude);
* writes only to the working tree (in Design; read-only in every other phase), the agent folder, the CLI's own
  sign-in folder and temporary folders;
* the network stays open: the model's API, the platform's MCP server on localhost, and web reading.

Gemini's own sandbox is off (it uses the same macOS mechanism, which can't nest); this one replaces it.

Codex is the exception: a ChatGPT Enterprise workspace can require Codex's own sandbox and approval rules, which
override anything passed on the command line, and Codex can't run its sandbox inside ours. So Codex runs outside
``sandbox-exec`` and its commands run under a Codex permissions profile with the same limits: no reads of the data
folder (except the working tree) or the credential folders, writes only to the working tree in Design and to
temporary folders, and no network for commands. The Codex process itself (the model and the platform's MCP tools)
is not sandboxed, as with Claude Code.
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
from .claude_agent import (IDLE_TIMEOUT, PHASE_BUILTINS, PHASE_TIMEOUT, TOOL_TIMEOUT_MS, AgentError, agent_env,
                           phase_limit, supervise)
from .jobs import sandbox_available
from .models import Phase
from .prompts import SYSTEM_PROMPT, nudge, phase_message
from .toolserver import SERVER_NAME

PROVIDERS = {"claude": "Claude", "codex": "ChatGPT", "gemini": "Gemini"}
TOKEN_ENV = "AUTORESEARCH_MCP_TOKEN"
# Folders no agent may read: other tools' credentials.
SECRET_DIRS = (".config/gcloud", ".aws", ".ssh", ".claude", ".config/anthropic", ".azure", ".kube", ".docker",
               ".netrc", ".git-credentials", ".config/gh")
UNAVAILABLE_MARKERS = ("usage limit", "rate limit", "limit reached", "rate_limit", "quota", "429", "resource_exhausted",
                       "not logged in", "login", "unauthorized", "401", "expired", "authenticate", "overloaded",
                       "capacity", "sign in", "sign-in", "refresh", "manual authorization", "out of credits")
# Output that means the CLI stopped to ask for an interactive sign-in, which would otherwise hang until the timeout.
AUTH_PROMPTS = ("opening authentication page", "do you want to continue? [y/n]", "please visit the following url",
                "enter the authorization code", "waiting for authentication")


def sandbox_profile(*, data: Path, worktree: Path, agent_dir: Path, auth_dirs: Sequence[Path],
                    write_worktree: bool) -> str:
    """The Seatbelt profile for one agent call. Later rules override earlier ones."""
    q = lambda p: json.dumps(str(Path(p).expanduser().resolve()))  # noqa: E731 - an SBPL string literal
    home = Path.home()
    secrets = " ".join(f"(subpath {q(home / d)})" for d in SECRET_DIRS)
    general = [*auth_dirs, "/private/tmp", "/private/var/folders"]
    mine = [agent_dir] + ([worktree] if write_worktree else [])
    paths = lambda ps: " ".join(f"(subpath {q(p)})" for p in ps)  # noqa: E731
    return "".join([
        "(version 1)", "(allow default)",
        f"(deny file-read* (subpath {q(data)}) {secrets})",
        f"(allow file-read* (subpath {q(worktree)}) (subpath {q(agent_dir)}))",
        "(allow file-read-metadata)",
        "(deny file-write*)",
        f"(allow file-write* {paths(general)} (subpath \"/dev\"))",
        f"(deny file-write* (subpath {q(data)}))",  # wherever the data folder is, even under a temporary folder
        f"(allow file-write* {paths(mine)})",
    ])


class CliAgent:
    """What Codex and Gemini agents share: the sandbox, the process, the transcript, the nudge."""

    provider = ""
    command: list[str]

    def __init__(self, *, data: Path, command: Sequence[str] | None = None, model: str | None = None,
                 timeout: float = PHASE_TIMEOUT, sandbox: bool | None = None, extra_env: dict[str, str] | None = None,
                 idle_timeout: float = IDLE_TIMEOUT):
        self.data = Path(data)
        if command is not None:
            self.command = list(command)
        self.model = model or None
        self.timeout = timeout  # every phase but design, which has none
        self.idle_timeout = idle_timeout
        self.sandbox = sandbox_available() if sandbox is None else sandbox
        self.extra_env = extra_env or {}
        self.session_id: str | None = None
        self.results: list[dict] = []

    # -- what each CLI provides
    def auth_dirs(self) -> list[Path]:
        raise NotImplementedError

    def argv(self, phase: Phase, ctx: Context, prompt: str, url: str, token: str) -> tuple[list[str], dict, bytes]:
        """(argv, extra environment, stdin)."""
        raise NotImplementedError

    def on_event(self, event: dict, state: dict) -> None:
        raise NotImplementedError

    def outcome(self, state: dict) -> tuple[bool, str]:
        """(ok, final text or error)."""
        raise NotImplementedError

    def cleanup(self, ctx: Context, phase: Phase) -> None:
        pass

    # -- the shared part
    async def work(self, phase: Phase, ctx: Context, tools: AgentTools) -> None:
        if phase not in PHASE_BUILTINS:
            return
        async with tools.serve() as (url, token):
            await self._call(phase, ctx, tools, url, token, phase_message(phase, ctx))
            follow_up = nudge(phase, tools.progress())
            if follow_up:
                await self._call(phase, ctx, tools, url, token, follow_up)

    own_sandbox = False  # True: the CLI sandboxes its own commands (see the module docstring), so no sandbox-exec

    def first_prompt(self, prompt: str) -> str:
        """Neither CLI takes an extra system prompt on the command line, so the first message carries it."""
        return prompt if self.session_id else f"{SYSTEM_PROMPT}\n\n---\n\n{prompt}"

    async def _call(self, phase: Phase, ctx: Context, tools: AgentTools, url: str, token: str, prompt: str) -> None:
        if ctx.worktree is None or ctx.agent_dir is None:
            raise AgentError("the engine gave this agent no working directory")
        exe = self.command[0]
        if shutil.which(exe) is None and not Path(exe).exists():
            raise AgentUnavailable(f"{PROVIDERS[self.provider]} isn't set up: the {exe!r} command wasn't found")
        argv, env_extra, stdin = self.argv(phase, ctx, prompt, url, token)
        if self.sandbox and not self.own_sandbox:
            profile = sandbox_profile(data=self.data, worktree=ctx.worktree, agent_dir=ctx.agent_dir,
                                      auth_dirs=self.auth_dirs(), write_worktree=phase == Phase.DESIGN)
            argv = ["sandbox-exec", "-p", profile, *argv]
        env = agent_env() | self.extra_env | env_extra | {TOKEN_ENV: token, "NO_BROWSER": "true"}
        tools.note_session(self.session_id)
        started = time.monotonic()
        state: dict = {"turns": 0, "text": "", "error": None, "usage": None}
        activity = [time.monotonic()]
        proc = await asyncio.create_subprocess_exec(
            *argv, cwd=ctx.worktree, env=env, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, start_new_session=True,
            limit=32 * 1024 * 1024)
        stderr = bytearray()

        async def feed() -> None:
            proc.stdin.write(stdin)
            await proc.stdin.drain()
            proc.stdin.close()

        async def read_stdout() -> None:
            with open(ctx.agent_dir / f"{phase}.jsonl", "ab") as transcript:
                async for line in proc.stdout:
                    activity[0] = time.monotonic()
                    transcript.write(line)
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(event, dict):
                        self.on_event(event, state)

        async def read_stderr() -> None:
            async for chunk in proc.stderr:
                stderr.extend(chunk)
                del stderr[:-8000]
                if any(p in bytes(stderr).decode(errors="replace").lower() for p in AUTH_PROMPTS):
                    state["error"] = f"{PROVIDERS[self.provider]} needs you to sign in again (Settings > Agents)"
                    _kill(proc)
                    return

        try:
            await supervise(proc, [feed(), read_stdout(), read_stderr()], phase,
                            total=phase_limit(phase, self.timeout), idle=self.idle_timeout, activity=activity,
                            busy=lambda: getattr(tools, "busy", 0) > 0)
        finally:
            self.cleanup(ctx, phase)

        ok, text = self.outcome(state)
        if not ok or proc.returncode != 0:
            detail = (state["error"] or "").strip() or bytes(stderr[-1500:]).decode(errors="replace").strip() \
                or f"exit code {proc.returncode}"
            if is_unavailable(detail, UNAVAILABLE_MARKERS):
                raise AgentUnavailable(f"{PROVIDERS[self.provider]} is unavailable: {detail[:500]}")
            raise AgentError(f"{self.provider} failed during {phase}: {detail[:1000]}")
        result = {"turns": state["turns"], "text": text, "usage": state["usage"]}
        self.results.append(result)
        tools._emit("agent", f"{ctx.node} {phase}: {state['turns']} tool calls in {time.monotonic() - started:.0f}s "
                             f"({PROVIDERS[self.provider]}). {text.strip()[:300]}",
                    {"phase": str(phase), "session_id": self.session_id, "provider": self.provider,
                     "num_turns": state["turns"], "usage": state["usage"]})


class CodexAgent(CliAgent):
    """ChatGPT through ``codex exec``, on the user's ChatGPT sign-in."""

    provider = "codex"
    command = ["codex"]
    own_sandbox = True
    # Codex features that reach past the working tree or start other agents.
    DISABLED = ("browser_use", "browser_use_external", "computer_use", "apps", "image_generation", "hooks",
                "multi_agent")

    def auth_dirs(self) -> list[Path]:
        return [Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")]

    def argv(self, phase, ctx, prompt, url, token):
        cmd = [*self.command, "exec"]
        if self.session_id:
            cmd += ["resume", self.session_id]
        # No --sandbox or --dangerously-bypass flag: either one switches Codex to its older settings and ignores
        # the permissions profile below.
        cmd += ["--json", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules"]
        for feature in self.DISABLED:
            cmd += ["--disable", feature]
        overrides = {
            "approval_policy": json.dumps("never"),  # nobody to ask; a workspace may still require on-request
            "default_permissions": json.dumps("pastoral"),
            "permissions.pastoral.filesystem": self._filesystem(ctx, write=phase == Phase.DESIGN),
            "permissions.pastoral.network.enabled": "false",
            f"mcp_servers.{SERVER_NAME}.url": json.dumps(url),
            f"mcp_servers.{SERVER_NAME}.bearer_token_env_var": json.dumps(TOKEN_ENV),
            f"mcp_servers.{SERVER_NAME}.tool_timeout_sec": str(TOOL_TIMEOUT_MS // 1000),
            f"mcp_servers.{SERVER_NAME}.startup_timeout_sec": "60",
            # exec mode can't ask anyone, so a tool needing approval is cancelled. The server lists only this
            # phase's platform tools, so they are all pre-approved.
            f"mcp_servers.{SERVER_NAME}.default_tools_approval_mode": json.dumps("approve"),
            "web_search": json.dumps("live"),
        }
        for key, value in overrides.items():
            cmd += ["-c", f"{key}={value}"]
        if self.model:
            cmd += ["-m", self.model]
        cmd.append("-")  # the prompt comes on stdin
        return cmd, {}, self.first_prompt(prompt).encode()

    def _filesystem(self, ctx: Context, *, write: bool) -> str:
        """The permissions profile's file rules, as a TOML inline table. The more specific path wins."""
        home = Path.home()
        access = "write" if write else "read"
        rules = {":root": "read", ":tmpdir": "write", str(Path(self.data).expanduser().resolve()): "deny"}
        rules |= {str(home / d): "deny" for d in SECRET_DIRS}
        if ctx.worktree is not None:
            rules[str(Path(ctx.worktree).resolve())] = access
        rules[":workspace_roots"] = {".": access}
        def toml(v):
            if isinstance(v, dict):
                return "{" + ", ".join(f"{json.dumps(k)}={toml(x)}" for k, x in v.items()) + "}"
            return json.dumps(v)
        return toml(rules)

    def on_event(self, event, state):
        kind = event.get("type")
        if kind == "thread.started" and event.get("thread_id"):
            self.session_id = event["thread_id"]
        elif kind == "item.completed":
            item = event.get("item") or {}
            if item.get("type") == "agent_message":
                state["text"] = item.get("text") or state["text"]
            elif item.get("type") in ("mcp_tool_call", "command_execution", "web_search", "file_change"):
                state["turns"] += 1
                if item.get("type") == "mcp_tool_call" and item.get("server") == SERVER_NAME and \
                        item.get("status") == "failed":
                    error = json.dumps(item.get("error") or "").lower()
                    if "connect" in error:
                        state["error"] = "the platform's MCP server failed to connect"
                    elif "approval" in error:  # Codex refused the call itself: nothing the agent did reached us
                        state["error"] = "Codex blocked the platform's tools (approval required in exec mode)"
        elif kind == "turn.completed":
            state["usage"] = event.get("usage")
            state["done"] = True
        elif kind == "turn.failed":
            state["error"] = ((event.get("error") or {}).get("message")) or "the turn failed"
        elif kind == "error":
            state["error"] = event.get("message") or "error"

    def outcome(self, state):
        return bool(state.get("done")) and not state["error"], state["text"]


class GeminiAgent(CliAgent):
    """Gemini through the Gemini CLI, on the user's Google sign-in (a personal account or Workspace)."""

    provider = "gemini"
    command = ["gemini"]
    ALWAYS_EXCLUDED = ("run_shell_command", "save_memory", "codebase_investigator", "activate_skill")
    WRITE_TOOLS = ("write_file", "replace")

    def auth_dirs(self) -> list[Path]:
        return [Path(os.environ.get("GEMINI_CLI_HOME") or Path.home()) / ".gemini"]

    def _settings_path(self, ctx: Context, phase: Phase) -> Path:
        return ctx.agent_dir / f"gemini-{phase}.json"

    def argv(self, phase, ctx, prompt, url, token):
        excluded = list(self.ALWAYS_EXCLUDED) + ([] if phase == Phase.DESIGN else list(self.WRITE_TOOLS))
        settings = {
            "mcpServers": {SERVER_NAME: {"httpUrl": url, "headers": {"Authorization": f"Bearer {token}"},
                                         "timeout": TOOL_TIMEOUT_MS, "trust": True}},
            "mcp": {"allowed": [SERVER_NAME]},
            "tools": {"exclude": excluded},
            "general": {"checkpointing": {"enabled": False}},
        }
        path = self._settings_path(ctx, phase)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # holds the bearer token
        with os.fdopen(fd, "w") as fh:
            json.dump(settings, fh)
        cmd = [*self.command, "--output-format", "stream-json", "--approval-mode", "yolo",
               "--allowed-mcp-server-names", SERVER_NAME, "--extensions", "none", "--skip-trust"]
        if self.model:
            cmd += ["--model", self.model]
        text = self.first_prompt(prompt)  # before the session exists, so the first call carries the system prompt
        if self.session_id:
            cmd += ["--resume", self.session_id]
        else:
            self.session_id = str(uuid.uuid4())
            cmd += ["--session-id", self.session_id]
        cmd += ["--prompt", text]
        return cmd, {"GEMINI_CLI_SYSTEM_SETTINGS_PATH": str(path)}, b""

    def cleanup(self, ctx, phase):
        self._settings_path(ctx, phase).unlink(missing_ok=True)

    def on_event(self, event, state):
        kind = event.get("type")
        if kind == "init" and event.get("session_id"):
            self.session_id = event["session_id"]
        elif kind == "message" and event.get("role") == "assistant":
            state["text"] = (state["text"] + (event.get("content") or "")) if event.get("delta") else \
                (event.get("content") or state["text"])
        elif kind == "tool_use":
            state["turns"] += 1
        elif kind == "tool_result" and event.get("status") == "error" and \
                SERVER_NAME in str(event.get("tool_id", "")) and "connect" in json.dumps(event).lower():
            state["error"] = "the platform's MCP server failed to connect"
        elif kind == "result":
            state["usage"] = event.get("stats")
            if event.get("status") not in (None, "success"):
                state["error"] = json.dumps(event.get("error") or event.get("status"))
            state["done"] = True
        elif kind == "error":
            state["error"] = event.get("message") or json.dumps(event)

    def outcome(self, state):
        return bool(state.get("done")) and not state["error"], state["text"]


def make_agent(provider: str, *, data: Path, settings: dict | None = None):
    """A fresh agent for one node, for a project on ``provider``."""
    settings = settings or {}
    if provider == "codex":
        return CodexAgent(data=data, model=settings.get("model"))
    if provider == "gemini":
        extra = {"GOOGLE_CLOUD_PROJECT": settings["project"]} if settings.get("project") else {}
        return GeminiAgent(data=data, model=settings.get("model"), extra_env=extra)
    raise ValueError(f"unknown provider {provider!r}")


def _kill(proc: asyncio.subprocess.Process) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
