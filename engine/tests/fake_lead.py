"""Stands in for `claude -p` as the lead in tests.

It records its arguments, lists the MCP tools it was given, makes the tool calls the next step of
$FAKE_LEAD_PLAN names (step N for the Nth call, counted from $FAKE_LEAD_LOG), prints stream-json
events, and appends what it saw to $FAKE_LEAD_LOG.
"""

import argparse
import itertools
import json
import os
import sys
import urllib.request
from pathlib import Path

ap = argparse.ArgumentParser(add_help=False)
ap.add_argument("-p", dest="prompt", required=True)
ap.add_argument("--mcp-config", required=True)
ap.add_argument("--session-id")
ap.add_argument("--resume")
args, _ = ap.parse_known_args()

log = Path(os.environ["FAKE_LEAD_LOG"])
done = len(log.read_text().splitlines()) if log.exists() else 0
step = json.loads(Path(os.environ["FAKE_LEAD_PLAN"]).read_text())[done]
server = json.loads(Path(args.mcp_config).read_text())["mcpServers"]["autoresearch"]
ids = itertools.count(1)


def rpc(method, params=None):
    msg = {"jsonrpc": "2.0", "method": method, "params": params or {}, "id": next(ids)}
    req = urllib.request.Request(server["url"], data=json.dumps(msg).encode(), method="POST",
                                 headers={**server["headers"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "fake", "version": "0"}})
session = args.session_id or args.resume
record = {"argv": sys.argv[1:], "cwd": os.getcwd(), "prompt": args.prompt, "session": session,
          "resumed": args.resume is not None, "tools": [t["name"] for t in rpc("tools/list")["result"]["tools"]],
          "env_leaks": sorted(k for k in os.environ if k.startswith(("ANTHROPIC_", "CLAUDE"))), "calls": []}
print(json.dumps({"type": "system", "subtype": "init", "session_id": session,
                  "mcp_servers": [{"name": "autoresearch", "status": "connected"}]}), flush=True)
for name, arguments in step["calls"]:
    print(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "name": f"mcp__autoresearch__{name}", "input": arguments}]}}), flush=True)
    result = rpc("tools/call", {"name": name, "arguments": arguments})["result"]
    record["calls"].append([name, result["isError"], result["content"][0]["text"][:300]])
with log.open("a") as fh:
    fh.write(json.dumps(record) + "\n")
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": step["reply"],
                  "session_id": session}), flush=True)
