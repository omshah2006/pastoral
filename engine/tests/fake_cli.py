"""Stands in for `codex exec` or `gemini` in tests: `fake_cli.py codex ...` or `fake_cli.py gemini ...`.

It finds the platform's MCP server the way each CLI would (Codex: `-c mcp_servers.autoresearch.*` plus the token
in an environment variable; Gemini: the settings file named by GEMINI_CLI_SYSTEM_SETTINGS_PATH), talks real MCP
over HTTP, follows the same plan as fake_claude.py, prints the CLI's own JSONL events, and appends what it saw to
$FAKE_CLAUDE_LOG.
"""

import itertools
import json
import os
import re
import sys
import urllib.request
import uuid
from pathlib import Path

which, argv = sys.argv[1], sys.argv[2:]
plan = json.loads(Path(os.environ["FAKE_CLAUDE_PLAN"]).read_text())
mode = plan.get("mode", "normal")


def flag(name):
    return argv[argv.index(name) + 1] if name in argv else None


if which == "codex":
    prompt = sys.stdin.read()
    resumed = argv[2] if argv[1:2] == ["resume"] else None
    session = resumed or str(uuid.uuid4())
    overrides = {}
    for i, a in enumerate(argv):
        if a == "-c":
            k, v = argv[i + 1].split("=", 1)
            overrides[k] = json.loads(v) if v.startswith('"') else v
    url = overrides["mcp_servers.autoresearch.url"]
    headers = {"Authorization": f"Bearer {os.environ[overrides['mcp_servers.autoresearch.bearer_token_env_var']]}"}
    settings = None
else:
    prompt = flag("--prompt")
    resumed = flag("--resume")
    session = resumed or flag("--session-id")
    settings = json.loads(Path(os.environ["GEMINI_CLI_SYSTEM_SETTINGS_PATH"]).read_text())
    server = settings["mcpServers"]["autoresearch"]
    url, headers = server["httpUrl"], server["headers"]

m = re.search(r"^Phase: (\w+)", prompt, re.M)
phase = m.group(1) if m else "nudge"
record = {"which": which, "argv": argv, "cwd": os.getcwd(), "phase": phase, "session": session,
          "resumed": resumed is not None, "calls": [], "settings": settings,
          "system_prompt": prompt.startswith("You are a research agent"),
          "env_leaks": sorted(k for k in os.environ if k.startswith(("ANTHROPIC_", "CLAUDE", "GOOGLE_APPLICATION")))}


def emit(event):
    print(json.dumps(event), flush=True)


def finish(text, error=False):
    record["result"] = text
    with open(os.environ["FAKE_CLAUDE_LOG"], "a") as fh:
        fh.write(json.dumps(record) + "\n")
    if which == "codex":
        if error:
            emit({"type": "error", "message": text})
            emit({"type": "turn.failed", "error": {"message": text}})
        else:
            emit({"type": "item.completed", "item": {"id": "x", "type": "agent_message", "text": text}})
            emit({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}})
    else:
        if error:
            emit({"type": "result", "status": "error", "error": {"message": text}})
        else:
            emit({"type": "message", "role": "assistant", "content": text, "delta": False})
            emit({"type": "result", "status": "success", "stats": {"total_tokens": 15}})
    sys.exit(1 if error else 0)


ids = itertools.count(1)


def rpc(method, params=None, notify=False):
    msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if not notify:
        msg["id"] = next(ids)
    req = urllib.request.Request(url, data=json.dumps(msg).encode(), method="POST",
                                 headers={**headers, "Content-Type": "application/json",
                                          "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(req) as resp:
        body = resp.read()
        return json.loads(body) if body else resp.status


def call(name, **arguments):
    res = rpc("tools/call", {"name": name, "arguments": arguments})["result"]
    record["calls"].append([name, res["isError"], res["content"][0]["text"][:300]])
    if which == "codex":
        emit({"type": "item.completed", "item": {"type": "mcp_tool_call", "server": "autoresearch", "tool": name,
                                                  "status": "failed" if res["isError"] else "completed"}})
    else:
        emit({"type": "tool_use", "tool_name": f"mcp_autoresearch_{name}"})
    return res


if which == "codex":
    emit({"type": "thread.started", "thread_id": session})
    emit({"type": "turn.started"})
else:
    emit({"type": "init", "session_id": session, "model": "fake"})

if mode == "auth":
    print("Opening authentication page in your browser. Do you want to continue? [Y/n]: ", file=sys.stderr,
          flush=True)
    sys.stdin.read()  # waits, as the real CLI does, until it is killed
    finish("never")
if mode == "limit":
    finish("You've hit your usage limit. Try again later.", error=True)

rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "fake", "version": "0"}})
rpc("notifications/initialized", notify=True)
record["tools"] = [t["name"] for t in rpc("tools/list")["result"]["tools"]]

hypotheses = {h["claim"]: h for h in plan["hypotheses"]}
if phase == "hypothesize":
    for h in plan["hypotheses"]:
        call("propose_hypothesis", claim=h["claim"], type=h["type"], relevance=0.5, decisiveness=0.5, est_cost=0.01, builds_on=[],
             lever=h["claim"].split()[1])
elif phase == "design":
    htype, claim = re.search(r"^Hypothesis \S+ \((\w+)\): (.+)$", prompt, re.M).groups()
    h = hypotheses[claim]
    call("lock_preregistration", claim=claim, type=htype, metric="loss", evidence="statistical", prediction="it helps",
         expected={"loss": [-0.01, 0.01], "accuracy": [-0.01, 0.01]})
    target = Path(h["file"])
    target.write_text(target.read_text().replace(h["old"], h["new"], 1))
    call("commit", message=f"apply: {claim}")
elif phase == "analyze":
    call("get_results")
    call("write_analysis", text="matches the prediction")
elif phase == "judge":
    pass

finish(f"fake {which} {phase} done")
