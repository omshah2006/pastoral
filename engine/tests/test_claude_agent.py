"""The Claude Code agent, end to end through a fake `claude` that speaks real MCP over HTTP."""

import asyncio
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from autoresearch import views
from autoresearch.claude_agent import ClaudeCodeAgent, agent_env
from autoresearch.engine import Engine
from autoresearch.jobs import FunctionBackend
from autoresearch.models import Phase, Status
from autoresearch.toolserver import ToolServer, mcp_tools_for
from test_engine import CONFIG, CONTRACT, simulated

FAKE = Path(__file__).with_name("fake_claude.py")
QUESTION = "What reduces loss?"
HYPOTHESES = [
    {"claim": "Setting a reduces loss", "type": "improvement", "file": "config.json", "old": '"a": 0', "new": '"a": 1'},
    {"claim": "Setting noop changes loss", "type": "explanation", "file": "config.json", "old": '"noop": 0', "new": '"noop": 1'},
]


@pytest.fixture
def baseline(tmp_path):
    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "unused.py"]}')
    (src / "config.json").write_text(CONFIG)
    return src


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Configure the fake claude; returns a function that reads back its invocation log."""
    log = tmp_path / "fake.log"
    plan_path = tmp_path / "plan.json"
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", str(plan_path))
    # Variables that must never reach an agent process.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SIMPLE", "1")

    def configure(mode="normal"):
        plan_path.write_text(json.dumps({"mode": mode, "hypotheses": HYPOTHESES}))

    def calls():
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    configure.calls = calls
    return configure


def run(tmp_path, baseline, budget=4):
    engine = Engine(tmp_path / "home", agents=lambda: ClaudeCodeAgent(command=[sys.executable, str(FAKE)]),
                    backend=FunctionBackend(simulated({"a": 0.2})))
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=budget)
    asyncio.run(engine.run(pid))
    return engine, pid


def test_full_loop_through_claude_processes(tmp_path, baseline, fake):
    fake()
    engine, pid = run(tmp_path, baseline)
    assert engine.errors == []
    nodes = {n.text: n for n in engine.store.nodes(pid)}
    a, noop = nodes["Setting a reduces loss"], nodes["Setting noop changes loss"]
    assert a.status == Status.MERGED
    assert noop.status == Status.CLOSED and noop.reason.startswith("refuted")

    log = fake.calls()
    assert all(entry["env_leaks"] == [] for entry in log), "API keys and parent CLAUDE* vars are scrubbed"
    assert all("--restricted" in e["argv"] and "--strict-mcp-config" in e["argv"] for e in log)

    by_node: dict[str, list[dict]] = {}
    for entry in log:
        by_node.setdefault(entry["session"], []).append(entry)
    a_calls = by_node[a.agent_session]
    # A surprise (loss fell 0.2, predicted no change) gets an analysis; every trial ends with the agent picking the
    # hypothesis's next move.
    assert [e["phase"] for e in a_calls] == ["design", "analyze", "conclude"]
    assert [e["resumed"] for e in a_calls] == [False, True, True]  # one session per node
    assert [e["phase"] for e in by_node[noop.agent_session]] == ["design", "conclude"]  # as predicted: no analysis
    conclude = a_calls[2]
    assert conclude["tools"] == mcp_tools_for(Phase.CONCLUDE) and "commit" not in conclude["tools"]
    assert conclude["argv"][conclude["argv"].index("--tools") + 1] == "Read,Glob,Grep,WebSearch,WebFetch"
    assert noop.analysis.startswith("As predicted:")

    design, analyze = a_calls[0], a_calls[1]
    assert design["tools"] == mcp_tools_for(Phase.DESIGN)
    assert design["argv"][design["argv"].index("--tools") + 1] == "Read,Edit,Write,Glob,Grep,WebSearch,WebFetch"
    assert design["calls"][0][:2] == ["get_results", True]  # refused before the lock
    assert ["commit", False] in [c[:2] for c in design["calls"]]
    assert analyze["argv"][analyze["argv"].index("--tools") + 1] == "Read,Glob,Grep,WebSearch,WebFetch"
    assert "commit" not in analyze["tools"]
    assert ["commit", True] in [c[:2] for c in analyze["calls"]]  # refused after results
    assert design["cwd"].endswith("/worktrees/" + a.label)

    question = next(e for e in log if e["phase"] == "hypothesize")
    assert question["cwd"].endswith("/worktrees/Q1") and question["tools"] == mcp_tools_for(Phase.HYPOTHESIZE)
    assert not list((engine.home / "projects" / "sim" / "agents").glob("*/mcp-*.json")), "token files are removed"
    assert (engine.home / "projects" / "sim" / "agents" / a.label / "design.jsonl").exists()


def test_unfinished_design_gets_one_nudge(tmp_path, baseline, fake):
    fake("lazy")
    engine, pid = run(tmp_path, baseline)
    a = next(n for n in engine.store.nodes(pid) if n.text == "Setting a reduces loss")
    assert a.status == Status.MERGED
    nudges = [e for e in fake.calls() if e["phase"] == "nudge" and e["session"] == a.agent_session]
    assert len(nudges) == 1 and nudges[0]["resumed"]


def test_agent_failure_parks_the_node(tmp_path, baseline, fake):
    fake("fail")
    engine, pid = run(tmp_path, baseline)
    q = engine.store.node_by_label(pid, "Q1")
    assert q.status == Status.PARKED and "something broke" in q.reason
    assert engine.errors == []


def test_unavailable_claude_pauses_then_resumes(tmp_path, baseline, fake):
    fake("limit")
    engine, pid = run(tmp_path, baseline)
    q = engine.store.node_by_label(pid, "Q1")
    assert q.status == Status.PARKED and q.reason.startswith("waiting: ") and "usage limit" in q.reason
    assert any(e["kind"] == "paused" for e in engine.store.events(pid))
    # The limit message ends in a period of its own; the notice mustn't double it ("5pm.. Run again").
    assert not any(".." in e["message"] for e in engine.store.events(pid) if e["kind"] == "paused")
    assert engine.errors == []

    fake("normal")  # the limit resets
    asyncio.run(engine.run(pid))
    assert engine.store.node_by_label(pid, "Q1").status == Status.DONE
    a = next(n for n in engine.store.nodes(pid) if n.text == "Setting a reduces loss")
    assert a.status == Status.MERGED
    assert any(e["kind"] == "requeued" and e["message"].startswith("Q1") for e in engine.store.events(pid))


def test_the_subscription_limit_wording_pauses_instead_of_failing_the_node(tmp_path, baseline, fake):
    # "You've hit your 5-hour limit · resets 8:30pm" was read as an ordinary failure: the question was set aside and
    # the run went on staffing agents that failed at once, asking for ideas over and over.
    fake("hit_limit")
    engine, pid = run(tmp_path, baseline)
    q = engine.store.node_by_label(pid, "Q1")
    assert q.status == Status.PARKED and q.reason.startswith("waiting: ") and "5-hour limit" in q.reason
    assert any(e["kind"] == "paused" for e in engine.store.events(pid))
    assert not any(e["kind"] == "agent_failed" for e in engine.store.events(pid))
    assert len(fake.calls()) == 1  # nothing else was staffed once it paused
    assert engine.errors == []


def test_a_transcript_shows_only_what_the_session_reported(tmp_path, baseline, fake):
    fake("normal")
    engine, pid = run(tmp_path, baseline)
    phase = views.node_detail(engine.store, pid, "Q1")["transcripts"][0]
    first = views.transcript(engine.store, pid, "Q1", phase)[0]
    # The fake's init line names its tools but no model or permission mode: no "None · None".
    assert first["kind"] == "init" and first["text"].startswith("tools: ") and "None" not in first["text"]
    # A line that is JSON but not an object is skipped, not a 500.
    path = tmp_path / "home" / "projects"
    path = next(path.glob(f"*/agents/Q1/{phase}.jsonl"), None) or next(path.rglob(f"Q1/{phase}.jsonl"))
    path.write_text('[1, 2]\n"text"\nnull\n' + path.read_text())
    assert views.transcript(engine.store, pid, "Q1", phase)[0] == first


def test_agent_env_scrubs_credentials(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "CLAUDECODE", "CLAUDE_CODE_SIMPLE",
              "GOOGLE_APPLICATION_CREDENTIALS", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(k, "x")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "seat-token")
    env = agent_env()
    assert env.get("CLAUDE_CODE_OAUTH_TOKEN") == "seat-token"
    assert not [k for k in env if k.startswith(("ANTHROPIC_", "GOOGLE_", "AWS_")) or k in ("CLAUDECODE", "CLAUDE_CODE_SIMPLE")]
    assert "PATH" in env and "HOME" in env


def test_tool_server_requires_a_live_token():
    class Tools:
        phase = Phase.HYPOTHESIZE

    def post(url, token, msg):
        headers = {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {token}"} if token else {})
        req = urllib.request.Request(url, data=json.dumps(msg).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, None

    async def main():
        server = ToolServer()
        await server.start()
        try:
            init = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2099-01-01"}}
            assert (await asyncio.to_thread(post, server.url, None, init))[0] == 401
            token = server.register(Tools())
            status, body = await asyncio.to_thread(post, server.url, token, init)
            assert status == 200 and body["result"]["protocolVersion"] == "2099-01-01"
            status, body = await asyncio.to_thread(post, server.url, token, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            assert [t["name"] for t in body["result"]["tools"]] == ["ledger", "propose_hypothesis", "search_papers", "paper_links"]
            call = {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "commit", "arguments": {"message": "x"}}}
            status, body = await asyncio.to_thread(post, server.url, token, call)
            assert body["result"]["isError"] and "not available in the hypothesize phase" in body["result"]["content"][0]["text"]
            server.revoke(token)
            assert (await asyncio.to_thread(post, server.url, token, init))[0] == 401
        finally:
            await server.stop()

    asyncio.run(main())


# -- design has no overall time limit; a silent agent is stopped -------------------------------------------------


def test_design_is_open_ended_but_a_silent_agent_is_stopped():
    import time as _time

    from autoresearch.claude_agent import AgentError, phase_limit, supervise
    from autoresearch.models import Phase

    assert phase_limit(Phase.DESIGN, 1800) is None and phase_limit(Phase.ANALYZE, 1800) == 1800

    async def run(script, *, total, idle, busy=lambda: False):
        proc = await asyncio.create_subprocess_exec(sys.executable, "-c", script, stdout=asyncio.subprocess.PIPE,
                                                    start_new_session=True)
        activity = [_time.monotonic()]

        async def read():
            async for _ in proc.stdout:
                activity[0] = _time.monotonic()

        await supervise(proc, [read()], Phase.DESIGN, total=total, idle=idle, activity=activity, busy=busy)
        return proc.returncode

    chatty = "import time\nfor _ in range(8):\n    print('working', flush=True); time.sleep(0.25)"
    assert asyncio.run(run(chatty, total=None, idle=1.0)) == 0  # 2 s of steady output outlasts a 1 s idle limit
    with pytest.raises(AgentError, match="stalled"):
        asyncio.run(run("import time; time.sleep(30)", total=None, idle=0.5))
    with pytest.raises(AgentError, match="timed out"):
        asyncio.run(run(chatty, total=0.6, idle=10))
    # silent while a platform tool runs (a long smoke test, a Lean check): not a stall
    assert asyncio.run(run("import time; time.sleep(1.5)", total=None, idle=0.5, busy=lambda: True)) == 0
