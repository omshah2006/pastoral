"""The lead: a conversation that turns a research idea into a project, then stays with it as the project's chat.

Before Start, the lead reads, searches the web, asks the user what it needs, and keeps a brief: the question, what is
already known (with sources), the directions worth exploring, whether there is a target metric, the standard of
evidence, and where the code, the Python environment and any held-back data live. The user can edit the brief
directly too. Start turns the brief into a project: the standard of evidence locks, the directions become the
research map, and the sources go into the ledger as external claims.

After Start the same conversation continues beside the graph. The lead reads the ledger to answer questions, and on
the user's word opens or retires directions and asks the research loop new questions. It can't change the standard of
evidence: every finding keeps the standard it was judged under.

Each reply is one ``claude -p`` call that resumes the lead's session, boxed in like the research agents (see
``claude_agent``), except that it may also search and read the web.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Protocol, Sequence

from .agents import AgentUnavailable, ToolError, is_unavailable
from .claude_agent import DEFAULT_MODEL, UNAVAILABLE_MARKERS, _kill, agent_env
from .contract import CHECK_KINDS, Contract, contract_from, whole
from .db import Store
from .scheduler import normalize_claim
from .toolserver import SERVER_NAME, ToolServer, ToolSpec

log = logging.getLogger("autoresearch.lead")

NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
MAX_BUDGET = 64  # agents at once; the app's stepper goes this high
MAX_DIRECTIONS = 8

DEFAULTS: dict[str, Any] = {
    "name": "",  # the project's name
    "question": "",  # the root question
    "background": "",  # what is already known, in the lead's words; research agents read it
    "sources": [],  # [{title, url, note}]: prior work; becomes external claims in the ledger at Start
    "directions": [],  # [{name, description}]: the first research map; empty lets the first agent draw it
    "target": [],  # metrics as in the contract; empty for a project that looks for findings, not a better number
    "checks": [],  # check kinds that count; empty means the default for the target
    "baseline": None,  # an existing code folder (absolute path); none starts from a skeleton
    "python": None,  # the Python interpreter experiments run with (absolute path); none means the engine's own
    "heldout": None,  # a folder of held-back data or models, kept from agents (absolute path)
    "budget": 2,  # agents at once
    "discovery_seeds": None,
    "replication_seeds": None,
    "open_items": [],  # what the lead still needs from the user
}
LOCKED_AT_START = set(DEFAULTS)  # after Start the brief is a record of how the project began


class Busy(Exception):
    """The lead is still answering the last message."""


# --------------------------------------------------------------------- the brief


def _text(value: Any, what: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be text")
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"keep {what} under {limit} characters")
    return value


def _path(value: Any, what: str, *, folder: bool) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    path = Path(_text(value, what, 1000)).expanduser()
    if not path.is_absolute():
        raise ValueError(f"{what} must be an absolute path")
    if folder and not path.is_dir():
        raise ValueError(f"no folder at {path}")
    if not folder and not (path.is_file() and os.access(path, os.X_OK)):
        raise ValueError(f"no program at {path}")
    return str(path)


def _items(value: Any, what: str, limit: int) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{what} must be a list")
    if len(value) > limit:
        raise ValueError(f"keep {what} to {limit} or fewer")
    return value


def clean_field(key: str, value: Any) -> Any:
    """One brief field, checked. Raises ValueError with a message the lead or the user can act on."""
    if key == "name":
        name = _text(value, "the name", 64)
        if name and not NAME_RE.fullmatch(name):
            raise ValueError("the name must be 1-64 letters, digits, '.', '_' or '-', starting with a letter or digit")
        return name
    if key == "question":
        return _text(value, "the question", 2000)
    if key == "background":
        return _text(value, "the background", 20000)
    if key == "sources":
        out = []
        for s in _items(value, "sources", 50):
            if not isinstance(s, dict) or not str(s.get("title") or "").strip():
                raise ValueError("each source needs a title")
            out.append({"title": _text(s["title"], "a source's title", 300),
                        "url": _text(s.get("url") or "", "a source's url", 1000),
                        "note": _text(s.get("note") or "", "a source's note", 2000)})
        return out
    if key == "directions":
        out, seen = [], set()
        for d in _items(value, "directions", MAX_DIRECTIONS):
            if not isinstance(d, dict):
                raise ValueError("each direction needs a name and a description")
            name = " ".join(_text(d.get("name") or "", "a direction's name", 80).split())
            if not name:
                raise ValueError("each direction needs a name")
            if normalize_claim(name) in seen:
                raise ValueError(f"two directions are both {name!r}")
            seen.add(normalize_claim(name))
            out.append({"name": name, "description": _text(d.get("description") or "", "a direction's description",
                                                           1000)})
        return out
    if key == "target":
        target = _items(value, "target metrics", 10)
        contract_from({"metrics": target, "open_ended": True})  # raises if a metric is malformed
        return [{"name": str(m["name"]), "direction": str(m["direction"]), "min_effect": float(m["min_effect"]),
                 "description": str(m.get("description") or "")} for m in target]
    if key == "checks":
        checks = _items(value, "checks", len(CHECK_KINDS))
        bad = [c for c in checks if c not in CHECK_KINDS]
        if bad:
            raise ValueError(f"unknown check kinds: {', '.join(map(str, bad))}; choose from {', '.join(CHECK_KINDS)}")
        return list(dict.fromkeys(checks))
    if key in ("baseline", "heldout"):
        return _path(value, "the baseline folder" if key == "baseline" else "the held-back folder", folder=True)
    if key == "python":
        return _path(value, "the Python interpreter", folder=False)
    if key == "budget":
        return whole(value, "the budget", 1, MAX_BUDGET)
    if key in ("discovery_seeds", "replication_seeds"):
        return None if value is None else whole(value, key.replace("_", " "), 2, 100)
    if key == "open_items":
        return [_text(item, "an open item", 500) for item in _items(value, "open items", 10)]
    raise ValueError(f"the brief has no field {key!r}; its fields are {', '.join(DEFAULTS)}")


def edit(brief: dict, changes: dict) -> dict:
    if not isinstance(changes, dict) or not changes:
        raise ValueError("say which brief fields to change")
    new = dict(brief)
    for key, value in changes.items():
        new[key] = clean_field(key, value)
    return new


def contract_of(brief: dict) -> Contract:
    body: dict[str, Any] = {"metrics": brief["target"], "open_ended": not brief["target"], "checks": brief["checks"]}
    for key in ("discovery_seeds", "replication_seeds"):
        if brief.get(key) is not None:
            body[key] = brief[key]
    return contract_from(body)


def missing(brief: dict) -> list[str]:
    """What Start still needs, in words the user can act on. Empty when the brief is ready."""
    out = []
    if not brief["name"]:
        out.append("a project name")
    if not brief["question"]:
        out.append("the research question")
    try:
        contract_of(brief)
    except ValueError as e:
        out.append(f"a valid standard of evidence ({e})")
    if brief["target"] and not brief["baseline"]:
        out.append("baseline code that reports the target metric (a target needs something to improve)")
    if brief["baseline"]:
        base = Path(brief["baseline"])
        if not base.is_dir():
            out.append(f"the baseline folder, which is no longer at {base}")
        elif not (base / ".autoresearch" / "project.json").exists():
            out.append(f"a run manifest in the baseline folder ({base}/.autoresearch/project.json): it names the "
                       "command the platform runs, which must accept --seed, --splits and --out")
        if brief["heldout"] and Path(brief["heldout"]).resolve().is_relative_to(base.resolve()):
            out.append("a held-back folder outside the baseline folder (anything in the baseline is copied where "
                       "agents can read it)")
    for key in ("heldout", "python"):
        if brief[key] and not Path(brief[key]).exists():
            out.append(f"the {'held-back folder' if key == 'heldout' else 'Python interpreter'}, which is no longer "
                       f"at {brief[key]}")
    return out


def brief_of(row) -> dict:
    return DEFAULTS | json.loads(row["brief"])


def background_text(brief: dict) -> str:
    """What research agents read about the work that came before the project."""
    parts = [brief["background"]] if brief["background"] else []
    if brief["sources"]:
        parts.append("Sources:\n" + "\n".join(f"- {s['title']}" + (f" ({s['url']})" if s["url"] else "")
                                             + (f": {s['note']}" if s["note"] else "") for s in brief["sources"]))
    return "\n\n".join(parts)


# ------------------------------------------------------------- a skeleton project

SKELETON_RUN = '''"""The entry point the platform runs: python run.py --seed N --splits val[,test] --out metrics.jsonl

It loads the run's config, imports the module the config names under "module" (default: experiment), calls its
run() once per requested split, and writes one line per measure. Each hypothesis keeps its own module and config,
for example experiments/H12.py and experiments/H12.json with "module": "experiments.H12", so parallel work never
edits the same files. The platform names the config a check runs in .autoresearch/run.json; without one, config.json.
This file rarely needs to change.
"""

import argparse
import importlib
import json
import os


def config_path() -> str:
    try:
        with open(".autoresearch/run.json") as fh:
            return json.load(fh)["config"]
    except FileNotFoundError:
        return "config.json"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--splits", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    with open(config_path()) as fh:
        config = json.load(fh)
    module = importlib.import_module(config.get("module", "experiment"))
    with open(args.out, "w") as out:
        for split in args.splits.split(","):
            measures = module.run(config, seed=args.seed, split=split, heldout=os.environ.get("AUTORESEARCH_HELDOUT"))
            for name, value in measures.items():
                out.write(json.dumps({"split": split, "metric": name, "value": float(value)}) + "\\n")


if __name__ == "__main__":
    main()
'''

SKELETON_EXPERIMENT = '''"""An example experiment. Each hypothesis adds its own module and config instead of editing this one.

A module's run(config, *, seed, split, heldout) is called once per seed and split, and returns {measure: number}.

* Give each hypothesis its own files: experiments/H12.py, and experiments/H12.json with "module": "experiments.H12"
  plus the settings its check's conditions change. Shared helpers go in their own modules; don't change another
  hypothesis's files or config.json.
* A computation check reports 1 (pass) or 0 (fail). Run on varying inputs, it also names must_fail settings where it
  has to report 0 (a known-false input, a planted counterexample). Report 0 there; don't raise.
* The seed must decide every random choice, so a run can be repeated.
* split is "val" for discovery runs. Confirmation runs (for a result picked from a sweep or refined over trials) use
  "test": in a project with a held-back folder, heldout is its path then (and None otherwise); never read held-back
  data on "val".
* Files a hypothesis downloaded with the platform's download tool are committed under data/ (runs start in the
  repository root, so open "data/<name>"); data/SOURCES.json records each one's URL and SHA-256.
* Keep models and datasets fetched at run time in os.environ["AUTORESEARCH_CACHE"] (HF_HOME and TORCH_HOME already
  point there). Runs can write nowhere else except their own temporary folder.
"""


def run(config: dict, *, seed: int, split: str, heldout: str | None = None) -> dict[str, float]:
    return {"ready": 1.0}
'''


def write_skeleton(folder: Path, brief: dict) -> Path:
    """A starting repository for a project with no code yet: the run protocol, an empty config and the brief."""
    folder.mkdir(parents=True)
    (folder / ".autoresearch").mkdir()
    python = brief["python"] or "python"
    (folder / ".autoresearch" / "project.json").write_text(json.dumps({"entrypoint": [python, "run.py"]}, indent=2) + "\n")
    (folder / "run.py").write_text(SKELETON_RUN)
    (folder / "experiment.py").write_text(SKELETON_EXPERIMENT)
    (folder / "config.json").write_text("{}\n")
    readme = [f"# {brief['name']}", "", brief["question"], ""]
    if background_text(brief):
        readme += ["## Background", "", background_text(brief), ""]
    (folder / "README.md").write_text("\n".join(readme))
    return folder


# ------------------------------------------------------------------ lead tools

_DIRECTION_ITEM = {"type": "object", "properties": {"name": {"type": "string"}, "description": {"type": "string"}},
                   "required": ["name", "description"], "additionalProperties": False}
_METRIC_ITEM = {"type": "object", "properties": {
    "name": {"type": "string"}, "direction": {"type": "string", "enum": ["min", "max"]},
    "min_effect": {"type": "number", "minimum": 0}, "description": {"type": "string"}},
    "required": ["name", "direction", "min_effect"], "additionalProperties": False}
_SOURCE_ITEM = {"type": "object", "properties": {"title": {"type": "string"}, "url": {"type": "string"},
                                                 "note": {"type": "string"}},
                "required": ["title"], "additionalProperties": False}
_PATH = {"type": ["string", "null"]}

LEAD_SPECS: dict[str, ToolSpec] = {
    "brief": ToolSpec(
        "The project brief as it stands, what Start still needs, and (after Start) the project's state.",
        {}, (), lambda t, a: t.brief(),
    ),
    "update_brief": ToolSpec(
        "Change fields of the brief. Pass only the fields to change; lists (sources, directions, target, checks, "
        "open_items) replace the whole list. The user sees the brief update live and presses Start when it's ready.",
        {"name": {"type": "string", "description": "Project name: letters, digits, '.', '_' or '-'."},
         "question": {"type": "string", "description": "The root research question, specific enough to test."},
         "background": {"type": "string", "description": "What is already known and where the open problem is, "
                                                         "for the research agents. Cite sources by title."},
         "sources": {"type": "array", "items": _SOURCE_ITEM, "description": "Prior work you actually read."},
         "directions": {"type": "array", "items": _DIRECTION_ITEM, "maxItems": MAX_DIRECTIONS,
                        "description": "3-6 broad lines of attack. Results decide how many agents each gets."},
         "target": {"type": "array", "items": _METRIC_ITEM,
                    "description": "Only for projects that improve a number. Empty for open-ended discovery."},
         "checks": {"type": "array", "items": {"type": "string", "enum": list(CHECK_KINDS)},
                    "description": "Check kinds that count as evidence. Empty means the default."},
         "baseline": _PATH | {"description": "Absolute path of existing code, or null to start from a skeleton."},
         "python": _PATH | {"description": "Absolute path of the Python interpreter whose environment has the "
                                           "packages the experiments need."},
         "heldout": _PATH | {"description": "Absolute path of held-back data or models, kept from agents."},
         "budget": {"type": "integer", "minimum": 1, "maximum": MAX_BUDGET, "description": "Agents at once."},
         "discovery_seeds": {"type": ["integer", "null"], "minimum": 2, "maximum": 100},
         "replication_seeds": {"type": ["integer", "null"], "minimum": 2, "maximum": 100},
         "open_items": {"type": "array", "items": {"type": "string"},
                        "description": "What you still need from the user, shown on the brief."}},
        (), lambda t, a: t.update_brief(**a),
    ),
    "project_status": ToolSpec(
        "The research ledger (hypotheses, verdicts, findings, directions; validation numbers only), the baseline "
        "versions, and whether the project is running.",
        {}, (), lambda t, a: t.project_status(),
    ),
    "open_direction": ToolSpec(
        "Open a new direction on the research map, when the user asks for one.",
        {"name": {"type": "string", "description": "2-6 words."}, "description": {"type": "string"}},
        ("name", "description"), lambda t, a: t.open_direction(**a),
    ),
    "retire_direction": ToolSpec(
        "Retire a direction, when the user asks. Its waiting ideas are set aside, not deleted.",
        {"direction": {"type": "string", "description": "Its label, e.g. 'D3'."}, "reason": {"type": "string"}},
        ("direction", "reason"), lambda t, a: t.retire_direction(**a),
    ),
    "ask_question": ToolSpec(
        "Put a question to the research loop, when the user asks. An agent picks it up next and proposes "
        "hypotheses for it.",
        {"question": {"type": "string"},
         "parent": {"type": "string", "description": "Optional: the node it follows from, e.g. 'H4' or 'Q2'."}},
        ("question",), lambda t, a: t.ask_question(**a),
    ),
}
DRAFT_TOOLS = ["brief", "update_brief"]
PROJECT_TOOLS = ["brief", "project_status", "open_direction", "retire_direction", "ask_question"]


class LeadTools:
    """What the lead can do, bound to one draft. Before Start it edits the brief; after, it acts on the project."""

    def __init__(self, leads: Leads, draft_id: int):
        self._leads = leads
        self.draft_id = draft_id
        self.calls: list[str] = []

    @property
    def _row(self):
        return self._leads.store.draft(self.draft_id)

    @property
    def project_id(self) -> int | None:
        return self._row["project_id"]

    @property
    def stage(self) -> str:
        return "started" if self.project_id else "drafting"

    def available(self) -> list[str]:
        return PROJECT_TOOLS if self.project_id else DRAFT_TOOLS

    def _require(self, tool: str) -> None:
        self.calls.append(tool)
        if tool not in self.available():
            raise ToolError(f"{tool} is not available {'after Start' if self.project_id else 'before Start'}")

    @contextlib.asynccontextmanager
    async def serve(self) -> AsyncIterator[tuple[str, str]]:
        server = self._leads.tool_server
        await server.start()
        token = server.register_toolbox(self, LEAD_SPECS, self.available,
                                        lambda: "this stage of the project" if self.project_id else "the draft")
        try:
            yield server.url, token
        finally:
            server.revoke(token)

    # -- every stage ---------------------------------------------------------

    def brief(self) -> dict:
        self._require("brief")
        brief = brief_of(self._row)
        out: dict[str, Any] = {"stage": self.stage, "brief": brief}
        if self.project_id:
            out["standard_of_evidence"] = "locked at Start"
        else:
            out["missing_for_start"] = missing(brief)
        return out

    # -- before Start ----------------------------------------------------------

    def update_brief(self, **changes: Any) -> dict:
        self._require("update_brief")
        try:
            self._leads.edit(self.draft_id, changes, by="lead")
        except ValueError as e:
            raise ToolError(str(e)) from None
        return {"missing_for_start": missing(brief_of(self._row))}

    # -- after Start -------------------------------------------------------------

    def project_status(self) -> dict:
        self._require("project_status")
        pid = self.project_id
        engine = self._leads.engine_for(pid)
        rt = engine.runtime(pid)
        versions = [{"version": v["version"], "note": v["note"]} for v in engine.store.versions(pid)]
        return {"running": self._leads.is_running(pid), "budget": engine.store.project(pid)["budget"],
                "versions": versions, "ledger": engine.ledger(rt)}

    def open_direction(self, name: str, description: str) -> str:
        self._require("open_direction")
        d = self._leads.engine_for(self.project_id).add_direction(self.project_id, name, description, origin="user",
                                                                  reason="asked for in the chat")
        self._leads.kick(self.project_id)
        return f"{d.label} opened: {d.name}"

    def retire_direction(self, direction: str, reason: str) -> str:
        self._require("retire_direction")
        d = self._leads.engine_for(self.project_id).retire_direction(self.project_id, direction, reason)
        return f"{d.label} retired"

    def ask_question(self, question: str, parent: str | None = None) -> str:
        self._require("ask_question")
        if not question.strip():
            raise ToolError("the question is empty")
        try:
            label = self._leads.engine_for(self.project_id).ask(self.project_id, question.strip(), parent or None)
        except KeyError:
            raise ToolError(f"there is no node {parent!r}") from None
        self._leads.kick(self.project_id)
        return f"queued as {label}"


# --------------------------------------------------------------------- the lead


@dataclass
class Turn:
    """One message for the lead to answer."""
    draft_id: int
    prompt: str  # the user's message, after any platform notes
    session_id: str | None  # the lead's session so far; None for the first message
    workdir: Path  # its working directory (empty; file tools are confined to it and to read_dirs)
    private: Path  # outside workdir: the MCP config with its bearer token, and transcripts
    read_dirs: list[str] = field(default_factory=list)  # folders it may read: the baseline


@dataclass
class Reply:
    text: str
    session_id: str | None


class Lead(Protocol):
    async def reply(self, turn: Turn, tools: LeadTools, activity: Callable[[str], None]) -> Reply: ...


class LeadError(RuntimeError):
    pass


def describe_tool(name: str, args: dict) -> str | None:
    """A few words for the app while the lead works."""
    short = name.removeprefix(f"mcp__{SERVER_NAME}__")
    if short == "WebSearch":
        return f"Searching the web: {str(args.get('query') or '')[:120]}"
    if short == "WebFetch":
        return f"Reading {str(args.get('url') or '')[:200]}"
    if short in ("Read", "Glob", "Grep"):
        return f"Looking at {str(args.get('file_path') or args.get('path') or args.get('pattern') or 'files')[:200]}"
    return {"update_brief": "Updating the brief", "project_status": "Reading the project's ledger",
            "open_direction": "Opening a direction", "retire_direction": "Retiring a direction",
            "ask_question": "Asking the research loop a question", "brief": None}.get(short, short)


class ClaudeLead:
    """The lead as a headless Claude Code session. One ``claude -p`` call per message."""

    BUILTINS = ("Read", "Glob", "Grep", "WebSearch", "WebFetch")

    def __init__(self, *, command: Sequence[str] = ("claude",), model: str = DEFAULT_MODEL, effort: str | None = None,
                 timeout: float = 1200.0):
        self.command = list(command)
        self.model = model
        self.effort = effort
        self.timeout = timeout

    def argv(self, turn: Turn, mcp_config: Path, session_id: str, new: bool) -> list[str]:
        from .prompts import LEAD_PROMPT

        builtins = list(self.BUILTINS)
        mcp = [f"mcp__{SERVER_NAME}__{name}" for name in LEAD_SPECS]
        argv = [
            *self.command, "-p", turn.prompt,
            "--output-format", "stream-json", "--verbose",
            "--model", self.model,
            "--restricted", "--strict-mcp-config", "--mcp-config", str(mcp_config),
            "--tools", ",".join(builtins),  # --restricted drops WebFetch unless --tools names it
            "--allowedTools", ",".join(builtins + mcp),
            "--permission-mode", "dontAsk", "--permission-prompts", "none",
        ]
        for folder in turn.read_dirs:
            argv += ["--add-dir", folder]
        if self.effort:
            argv += ["--effort", self.effort]
        if new:
            argv += ["--session-id", session_id, "--append-system-prompt", LEAD_PROMPT]
        else:
            argv += ["--resume", session_id]
        return argv

    async def reply(self, turn: Turn, tools: LeadTools, activity: Callable[[str], None]) -> Reply:
        if shutil.which(self.command[0]) is None and not Path(self.command[0]).exists():
            raise LeadError(f"{self.command[0]!r} not found; install Claude Code and log in")
        new = turn.session_id is None
        session_id = turn.session_id or str(uuid.uuid4())
        async with tools.serve() as (url, token):
            config = turn.private / f"mcp-{uuid.uuid4().hex[:8]}.json"
            fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # holds the bearer token
            with os.fdopen(fd, "w") as fh:
                json.dump({"mcpServers": {SERVER_NAME: {"type": "http", "url": url,
                                                        "headers": {"Authorization": f"Bearer {token}"}}}}, fh)
            try:
                result = await self._run(self.argv(turn, config, session_id, new), turn, activity)
            finally:
                config.unlink(missing_ok=True)
        return Reply(str(result.get("result") or "").strip(), session_id)

    async def _run(self, argv: list[str], turn: Turn, activity: Callable[[str], None]) -> dict:
        proc = await asyncio.create_subprocess_exec(
            *argv, cwd=turn.workdir, env=agent_env(), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=True, limit=32 * 1024 * 1024,
        )
        result: dict | None = None
        problem: str | None = None
        stderr = bytearray()

        async def read_stdout() -> None:
            nonlocal result, problem
            with open(turn.private / "transcript.jsonl", "ab") as transcript:
                async for line in proc.stdout:
                    transcript.write(line)
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    kind = event.get("type")
                    if kind == "system" and event.get("subtype") == "init":
                        for server in event.get("mcp_servers") or []:
                            if server.get("name") == SERVER_NAME and server.get("status") == "failed":
                                problem = "the platform's MCP server failed to connect"
                                _kill(proc)
                    elif kind == "assistant":
                        for block in (event.get("message") or {}).get("content") or []:
                            if isinstance(block, dict) and block.get("type") == "tool_use":
                                note = describe_tool(str(block.get("name")), block.get("input") or {})
                                if note:
                                    activity(note)
                    elif kind == "result":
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
            raise LeadError(f"the lead took longer than {self.timeout / 60:g} minutes") from None
        except asyncio.CancelledError:
            _kill(proc)
            raise
        if problem:
            raise LeadError(problem)
        text = (result or {}).get("result") or ""
        if result is None or result.get("is_error") or proc.returncode != 0:
            detail = text or bytes(stderr[-1000:]).decode(errors="replace").strip() or f"exit code {proc.returncode}"
            if is_unavailable(detail, UNAVAILABLE_MARKERS):
                raise AgentUnavailable(f"Claude is unavailable: {detail}")
            raise LeadError(f"the lead failed: {detail}")
        return result


# ------------------------------------------------------------------ the manager


class Leads:
    """Drafts and their conversations: one lead reply at a time per draft, in the background."""

    def __init__(self, home: Path, store: Store, *, lead: Callable[[], Lead], publish: Callable[[dict], None],
                 engine_for: Callable[[int], Any], is_running: Callable[[int], bool], kick: Callable[[int], None]):
        self.home = Path(home)
        self.store = store
        self.lead = lead
        self.publish = publish
        self.engine_for = engine_for
        self.is_running = is_running
        self.kick = kick
        self.tool_server = ToolServer()
        self.tasks: dict[int, asyncio.Task] = {}
        self.activity: dict[int, str] = {}

    # -- reads ---------------------------------------------------------------

    def busy(self, draft_id: int) -> bool:
        task = self.tasks.get(draft_id)
        return task is not None and not task.done()

    def summary(self, row) -> dict:
        brief = brief_of(row)
        return {"id": row["id"], "name": brief["name"], "question": brief["question"], "project_id": row["project_id"],
                "busy": self.busy(row["id"]), "activity": self.activity.get(row["id"]),
                "created_at": row["created_at"], "updated_at": row["updated_at"]}

    def view(self, draft_id: int) -> dict:
        row = self.store.draft(draft_id)
        brief = brief_of(row)
        return {**self.summary(row), "brief": brief,
                "missing": [] if row["project_id"] else missing(brief),
                "messages": self.store.chat(draft_id)}

    def drafts(self) -> list[dict]:
        return [self.summary(row) for row in self.store.drafts(started=False)]

    def for_project(self, pid: int) -> int:
        """The project's conversation. Projects made with the setup form get one when first opened."""
        row = self.store.draft_for_project(pid)
        if row is not None:
            return row["id"]
        project = self.store.project(pid)
        contract = Contract.from_json(project["contract"])
        root = next((n for n in self.engine_for(pid).store.nodes(pid) if n.origin == "root"), None)
        brief = DEFAULTS | {"name": project["name"], "question": root.text if root else "",
                            "target": [{"name": m.name, "direction": m.direction, "min_effect": m.min_effect,
                                        "description": m.description} for m in contract.metrics],
                            "budget": project["budget"]}
        draft_id = self.store.create_draft(brief, project_id=pid)
        self.store.add_chat(draft_id, "note", f"This is {project['name']}'s conversation with its lead. Ask about "
                                              "results, or ask it to open or retire directions or put a question to "
                                              "the research loop.")
        return draft_id

    # -- commands ------------------------------------------------------------------

    def create(self, text: str | None = None) -> int:
        draft_id = self.store.create_draft(dict(DEFAULTS))
        self.publish({"type": "draft", "draft": draft_id})
        if text and text.strip():
            self.send(draft_id, text)
        return draft_id

    def delete(self, draft_id: int) -> None:
        row = self.store.draft(draft_id)
        if row["project_id"]:
            raise ValueError("this conversation belongs to a project; it stays with the project")
        if self.busy(draft_id):
            self.tasks[draft_id].cancel()
        self.store.delete_draft(draft_id)
        shutil.rmtree(self.home / "drafts" / str(draft_id), ignore_errors=True)
        self.publish({"type": "draft", "draft": draft_id, "deleted": True})

    def edit(self, draft_id: int, changes: dict, *, by: str) -> dict:
        row = self.store.draft(draft_id)
        if row["project_id"]:
            raise ValueError("the project has started, so its brief is now a record of how it began; open or retire "
                             "directions and ask questions in the project instead")
        brief = edit(brief_of(row), changes)
        self.store.update_draft(draft_id, brief=brief)
        if by == "user":  # the lead hears about it with the next message
            self.store.add_chat(draft_id, "note", f"You edited the brief: {', '.join(changes)}.",
                                {"edited": sorted(changes)})
        self.publish({"type": "draft", "draft": draft_id})
        return brief

    def note(self, draft_id: int, text: str, data: dict | None = None) -> None:
        message = self.store.add_chat(draft_id, "note", text, data)
        self.publish({"type": "chat", "draft": draft_id, "project": self.store.draft(draft_id)["project_id"],
                      "message": message})

    def send(self, draft_id: int, text: str) -> dict:
        text = str(text or "").strip()
        if not text:
            raise ValueError("the message is empty")
        if len(text) > 20000:
            raise ValueError("keep a message under 20,000 characters")
        if self.busy(draft_id):
            raise Busy("the lead is still answering your last message")
        row = self.store.draft(draft_id)
        message = self.store.add_chat(draft_id, "user", text)
        self.publish({"type": "chat", "draft": draft_id, "project": row["project_id"], "message": message})
        self.tasks[draft_id] = asyncio.create_task(self._reply(draft_id), name=f"lead-{draft_id}")
        return message

    async def stop(self) -> None:
        tasks = [t for t in self.tasks.values() if not t.done()]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.tool_server.stop()

    # -- the reply ---------------------------------------------------------------

    def _prompt(self, draft_id: int) -> str:
        """The newest user message, after the notes since the lead last spoke (edits, Start)."""
        messages = self.store.chat(draft_id)
        last_lead = max((i for i, m in enumerate(messages) if m["role"] == "lead"), default=-1)
        notes = [m["text"] for m in messages[last_lead + 1:] if m["role"] == "note"]
        user = next(m["text"] for m in reversed(messages) if m["role"] == "user")
        if not notes:
            return user
        return "\n".join(f"[Platform note: {n}]" for n in notes) + "\n\n" + user

    async def _reply(self, draft_id: int) -> None:
        row = self.store.draft(draft_id)
        folder = self.home / "drafts" / str(draft_id)
        workdir, private = folder / "work", folder / "private"
        workdir.mkdir(parents=True, exist_ok=True)
        private.mkdir(parents=True, exist_ok=True)
        brief = brief_of(row)
        turn = Turn(draft_id, self._prompt(draft_id), row["lead_session"], workdir, private,
                    [brief["baseline"]] if brief["baseline"] and Path(brief["baseline"]).is_dir() else [])
        tools = LeadTools(self, draft_id)

        def activity(text: str) -> None:
            self.activity[draft_id] = text
            self.publish({"type": "lead_activity", "draft": draft_id, "text": text})

        started = time.monotonic()
        try:
            reply = await self.lead().reply(turn, tools, activity)
            if reply.session_id:
                self.store.update_draft(draft_id, lead_session=reply.session_id)
            text = reply.text or "(The lead finished without a reply.)"
            message = self.store.add_chat(draft_id, "lead", text,
                                          {"seconds": round(time.monotonic() - started), "tools": tools.calls})
            self.publish({"type": "chat", "draft": draft_id, "project": row["project_id"], "message": message})
        except asyncio.CancelledError:
            raise
        except AgentUnavailable as e:
            self.note(draft_id, f"{e} Send your message again once Claude is available.")
        except Exception as e:  # the chat says what happened; the engine log has the traceback
            log.exception("lead for draft %s failed", draft_id)
            self.note(draft_id, f"The lead stopped with an error: {e}")
        finally:
            self.activity.pop(draft_id, None)
            self.publish({"type": "draft", "draft": draft_id})


class ScriptedLead:
    """Answers from a script, for tests: each message's reply is a list of tool calls and then text."""

    def __init__(self, script: list[tuple[list[tuple[str, dict]], str]]):
        self.script = list(script)
        self.turns: list[Turn] = []

    async def reply(self, turn: Turn, tools: LeadTools, activity: Callable[[str], None]) -> Reply:
        self.turns.append(turn)
        calls, text = self.script.pop(0)
        results = []
        for name, args in calls:
            activity(describe_tool(name, args) or name)
            try:
                results.append(LEAD_SPECS[name].call(tools, args))
            except ToolError as e:
                results.append(f"error: {e}")
        text = text.replace("{results}", json.dumps(results, default=str))
        return Reply(text, turn.session_id or f"session-{turn.draft_id}")
