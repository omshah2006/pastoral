"""Stands in for `claude -p` in tests.

It parses the same flags, talks to the platform's MCP server over HTTP the way
Claude Code would, follows a plan from $FAKE_CLAUDE_PLAN, prints stream-json
events, and appends what it saw to $FAKE_CLAUDE_LOG.
"""

import argparse
import itertools
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ap = argparse.ArgumentParser(add_help=False)
ap.add_argument("-p", dest="prompt", required=True)
ap.add_argument("--mcp-config", required=True)
ap.add_argument("--session-id")
ap.add_argument("--resume")
args, _ = ap.parse_known_args()

plan = json.loads(Path(os.environ["FAKE_CLAUDE_PLAN"]).read_text())
mode = plan.get("mode", "normal")
m = re.search(r"^Phase: (\w+)", args.prompt, re.M)
phase = m.group(1) if m else "nudge"
session = args.session_id or args.resume
record = {
    "argv": sys.argv[1:], "cwd": os.getcwd(), "phase": phase, "session": session,
    "resumed": args.resume is not None, "calls": [],
    "env_leaks": sorted(k for k in os.environ if k.startswith(("ANTHROPIC_", "CLAUDE"))),
}


def emit(event):
    print(json.dumps(event), flush=True)


def finish(text, error=False):
    record["result"] = text
    with open(os.environ["FAKE_CLAUDE_LOG"], "a") as fh:
        fh.write(json.dumps(record) + "\n")
    emit({"type": "result", "subtype": "error_during_execution" if error else "success", "is_error": error,
          "result": text, "session_id": session, "num_turns": len(record["calls"])})
    sys.exit(1 if error else 0)


server = json.loads(Path(args.mcp_config).read_text())["mcpServers"]["autoresearch"]
ids = itertools.count(1)


def rpc(method, params=None, notify=False):
    msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if not notify:
        msg["id"] = next(ids)
    req = urllib.request.Request(
        server["url"], data=json.dumps(msg).encode(), method="POST",
        headers={**server["headers"], "Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
    )
    with urllib.request.urlopen(req) as resp:
        body = resp.read()
        return json.loads(body) if body else resp.status


def call(name, **arguments):
    res = rpc("tools/call", {"name": name, "arguments": arguments})["result"]
    record["calls"].append([name, res["isError"], res["content"][0]["text"][:300]])
    return res


init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "fake", "version": "0"}})
record["protocol"] = init["result"]["protocolVersion"]
record["notify_status"] = rpc("notifications/initialized", notify=True)
record["tools"] = [t["name"] for t in rpc("tools/list")["result"]["tools"]]
emit({"type": "system", "subtype": "init", "session_id": session, "tools": record["tools"],
      "mcp_servers": [{"name": "autoresearch", "status": "connected"}]})

if mode == "fail":
    finish("something broke", error=True)
if mode == "limit":
    finish("Claude AI usage limit reached. Your limit will reset at 5pm.", error=True)
if mode == "hit_limit":  # the subscription limit's wording: neither "usage limit" nor "limit reached"
    finish("You\u2019ve hit your 5-hour limit \u00b7 resets 8:30pm (America/Los_Angeles)", error=True)

hypotheses = {h["claim"]: h for h in plan["hypotheses"]}
if phase == "hypothesize":
    for h in plan["hypotheses"]:
        call("propose_hypothesis", claim=h["claim"], type=h["type"], relevance=0.5, decisiveness=0.5, est_cost=0.01, builds_on=[],
             lever=h["claim"].split()[1])
elif phase == "design":
    htype, claim = re.search(r"^Hypothesis \S+ \((\w+)\): (.+)$", args.prompt, re.M).groups()
    h = hypotheses[claim]
    call("get_results")  # not allowed before the lock; should come back as an error
    # Predicts no effect on anything, so a real effect is a surprise and gets an analysis.
    call("lock_preregistration", claim=claim, type=htype, metric="loss", evidence="statistical", prediction="it helps",
         expected={"loss": [-0.01, 0.01], "accuracy": [-0.01, 0.01]})
    target = Path(h["file"])
    target.write_text(target.read_text().replace(h["old"], h["new"], 1))
    call("smoke_test")
    if mode != "lazy":
        call("commit", message=f"apply: {claim}")
elif phase == "analyze":
    call("get_results")
    call("write_analysis", text="matches the prediction")
    call("commit", message="sneaky tweak")  # not allowed after results; should be an error
elif phase == "nudge" and "isn't committed" in args.prompt:
    call("commit", message="commit after nudge")

finish(f"fake {phase} done")
