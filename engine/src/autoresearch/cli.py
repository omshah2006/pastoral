"""Command line: ``autoresearch demo | status | doubt``."""

from __future__ import annotations

import argparse
import asyncio
import shutil
import sys
import time
from pathlib import Path

from . import demo, report
from .engine import Engine

QUIET = {"phase", "commit", "proposed", "staffed", "preregistered", "running", "note"}


def _printer(verbose: bool):
    start = time.monotonic()

    def show(event: dict) -> None:
        if verbose or event["kind"] not in QUIET:
            print(f"{time.monotonic() - start:6.1f}s  {event['kind']:<18} {event['message']}", flush=True)

    return show


def _engine(home: Path, verbose: bool) -> Engine:
    engine = Engine(home, agents=lambda: demo.script(), max_parallel=4)
    engine.listeners.append(_printer(verbose))
    return engine


def cmd_demo(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser()
    if home.exists():
        if not args.fresh:
            print(f"{home} exists; pass --fresh to replace it, or use another --home", file=sys.stderr)
            return 2
        shutil.rmtree(home)
    engine = _engine(home, args.verbose)
    pid = engine.create_project("toy-logreg", baseline=demo.EXAMPLE, contract=demo.CONTRACT,
                                question=demo.QUESTION, budget=args.budget)
    asyncio.run(engine.run(pid))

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
    engine.doubt(pid, args.finding)
    asyncio.run(engine.run(pid))
    print("\n" + report.findings(engine, pid))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autoresearch")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("demo", help="run a scripted research loop on the toy project")
    p.add_argument("--home", default="./demo-home", help="where the database, repos and runs go")
    p.add_argument("--budget", type=int, default=30, help="total agents (every staffing, seed round, replication)")
    p.add_argument("--fresh", action="store_true", help="delete --home first if it exists")
    p.add_argument("--no-doubt", action="store_true", help="skip pressing Doubt at the end")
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
