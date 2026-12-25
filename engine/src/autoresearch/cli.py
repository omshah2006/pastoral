"""Command line: ``autoresearch serve | demo | status | doubt``."""

from __future__ import annotations

import argparse
import asyncio
import logging
import shutil
import sys
import time
from pathlib import Path

from . import demo, report
from .claude_agent import DEFAULT_MODEL, ClaudeCodeAgent
from .engine import Engine
from .server import DEFAULT_HOME, serve

QUIET = {"phase", "commit", "proposed", "staffed", "preregistered", "running", "note"}


def _printer(verbose: bool):
    start = time.monotonic()

    def show(event: dict) -> None:
        if verbose or event["kind"] not in QUIET:
            print(f"{time.monotonic() - start:6.1f}s  {event['kind']:<18} {event['message']}", flush=True)

    return show


def _agents(kind: str, model: str):
    if kind == "claude":
        return lambda: ClaudeCodeAgent(model=model)
    return lambda: demo.script()


def _engine(home: Path, verbose: bool, agent: str = "scripted", model: str = DEFAULT_MODEL) -> Engine:
    engine = Engine(home, agents=_agents(agent, model))
    engine.listeners.append(_printer(verbose))
    return engine


def cmd_demo(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser()
    if home.exists():
        if not args.fresh:
            print(f"{home} exists; pass --fresh to replace it, or use another --home", file=sys.stderr)
            return 2
        shutil.rmtree(home)
    if args.agent == "claude":
        print(f"Agents: Claude Code ({args.model}) on your own login, {args.budget} at once. This uses your "
              f"plan's usage, and runs until the queue is empty: press Ctrl-C to stop.\n")
    engine = _engine(home, args.verbose, args.agent, args.model)
    pid = engine.create_project("toy-logreg", baseline=demo.EXAMPLE, contract=demo.CONTRACT,
                                question=demo.QUESTION, budget=args.budget)
    engine.store.set_agent(pid, args.agent)  # else it reads as 'claude', and serving this home would spend usage
    try:
        asyncio.run(engine.run(pid))
    except KeyboardInterrupt:  # agents are stopped; their nodes are re-queued on the next run
        print("\nStopped.")
        print("\n" + report.summary(engine, pid))
        return 130

    first = next((f for f in engine.store.findings(pid) if f.status == "established"), None)
    if first and not args.no_doubt:
        print(f"\nPressing Doubt on {first.label}…")
        engine.doubt(pid, first.label)
        asyncio.run(engine.run(pid))

    print("\n" + report.summary(engine, pid))
    if engine.errors:
        print(f"\n{len(engine.errors)} engine error(s); see events.", file=sys.stderr)
        return 1
    return 0


def _project(engine: Engine, name: str | None) -> int:
    rows = engine.store.projects()
    if not rows:
        raise SystemExit("no projects in this home")
    row = engine.store.project_by_name(name) if name else rows[-1]
    if row is None:
        raise SystemExit(f"no project named {name!r}")
    return row["id"]


def cmd_status(args: argparse.Namespace) -> int:
    engine = Engine(Path(args.home).expanduser(), agents=lambda: demo.script())
    print(report.summary(engine, _project(engine, args.project)))
    return 0


def cmd_doubt(args: argparse.Namespace) -> int:
    engine = _engine(Path(args.home).expanduser(), args.verbose)
    pid = _project(engine, args.project)
    # The run also staffs whatever is queued, so use the project's own agents, as the app would. The
    # script knows only the toy project: on any other it would fail and park every queued idea.
    engine.agents = _agents(engine.store.project(pid)["agent"], DEFAULT_MODEL)
    engine.doubt(pid, args.finding)
    asyncio.run(engine.run(pid))
    print("\n" + report.findings(engine, pid))
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s")
    return serve(args.home, port=args.port, model=args.model)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autoresearch")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("serve", help="run the engine as a local service for the Mac app")
    p.add_argument("--home", default=str(DEFAULT_HOME), help="where projects, the database and engine.json live")
    p.add_argument("--port", type=int, default=0, help="port on 127.0.0.1 (default: any free port)")
    p.add_argument("--model", default=DEFAULT_MODEL, help="model for Claude Code agents")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(fn=cmd_serve)

    p = sub.add_parser("demo", help="run a scripted research loop on the toy project")
    p.add_argument("--home", default="./demo-home", help="where the database, repos and runs go")
    p.add_argument("--budget", type=int, default=4, help="agents working at once (each takes the next idea when it finishes)")
    p.add_argument("--fresh", action="store_true", help="delete --home first if it exists")
    p.add_argument("--no-doubt", action="store_true", help="skip pressing Doubt at the end")
    p.add_argument("--agent", choices=["scripted", "claude"], default="scripted",
                   help="scripted (free, deterministic) or claude (real Claude Code agents)")
    p.add_argument("--model", default=DEFAULT_MODEL, help="model for --agent claude")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(fn=cmd_demo)

    p = sub.add_parser("status", help="print the graph, findings and progress")
    p.add_argument("--home", default="./demo-home")
    p.add_argument("--project")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("doubt", help="retest a finding on the current main")
    p.add_argument("finding", help="finding label, e.g. F1")
    p.add_argument("--home", default="./demo-home")
    p.add_argument("--project")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(fn=cmd_doubt)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
