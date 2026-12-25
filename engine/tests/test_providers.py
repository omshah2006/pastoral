"""Other agent providers: ChatGPT (Codex CLI) and Gemini (Gemini CLI), one provider per project.

* The full research loop runs through each CLI (a fake that speaks its flags and events and real MCP over HTTP).
* Each node keeps one session: the first call starts it with the system prompt, later phases resume it.
* Gemini gets no shell, and no file writes outside Design; every call is boxed in by the macOS sandbox, which hides
  the data folder (but the node's own working tree) and credential folders, and allows writes to the working tree
  only in Design.
* A CLI stopping to ask for a sign-in, or a usage limit, pauses the project instead of failing the node.
* Projects choose their provider at Start and can switch; settings and sign-in go through the API.
"""

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest

from autoresearch import providers
from autoresearch.cli_agents import CodexAgent, GeminiAgent, sandbox_profile
from autoresearch.engine import Engine
from autoresearch.jobs import FunctionBackend, sandbox_available
from autoresearch.models import Status
from test_claude_agent import HYPOTHESES, QUESTION
from test_engine import CONFIG, CONTRACT, simulated

FAKE = Path(__file__).with_name("fake_cli.py")


@pytest.fixture
def baseline(tmp_path):
    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "unused.py"]}')
    (src / "config.json").write_text(CONFIG)
    return src


@pytest.fixture
def fake(tmp_path, monkeypatch):
    log, plan = tmp_path / "fake.log", tmp_path / "plan.json"
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    monkeypatch.setenv("FAKE_CLAUDE_PLAN", str(plan))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "/should/not/leak.json")

    def configure(mode="normal"):
        plan.write_text(json.dumps({"mode": mode, "hypotheses": HYPOTHESES}))

    configure.calls = lambda: [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
    return configure


def run(tmp_path, baseline, which):
    home = tmp_path / "home"
    cls = CodexAgent if which == "codex" else GeminiAgent
    engine = Engine(home, agents=lambda: cls(data=home, command=[sys.executable, str(FAKE), which], sandbox=False),
                    backend=FunctionBackend(simulated({"a": 0.2})))
    pid = engine.create_project("sim", baseline=baseline, contract=CONTRACT, question=QUESTION, budget=2)
    asyncio.run(engine.run(pid))
    return engine, pid


@pytest.mark.parametrize("which", ["codex", "gemini"])
def test_the_research_loop_runs_through_each_cli(tmp_path, baseline, fake, which):
    fake()
    engine, pid = run(tmp_path, baseline, which)
    assert engine.errors == []
    nodes = {n.text: n for n in engine.store.nodes(pid)}
    assert nodes["Setting a reduces loss"].status == Status.MERGED
    assert nodes["Setting noop changes loss"].status == Status.CLOSED

    log = fake.calls()
    assert log and all(e["which"] == which for e in log)
    assert all(e["env_leaks"] == [] for e in log), "API keys and cloud credentials are scrubbed"
    sessions: dict[str, list[dict]] = {}
    for e in log:
        sessions.setdefault(e["session"], []).append(e)
    assert any(len(calls) > 1 for calls in sessions.values()), "a hypothesis's later phases resume its session"
    for calls in sessions.values():  # one session per node: started once, with the system prompt, then resumed
        assert calls[0]["system_prompt"] and not calls[0]["resumed"]
        assert all(c["resumed"] and not c["system_prompt"] for c in calls[1:])
    assert all(not any(err for _, err, _ in e["calls"]) for e in log), [e["calls"] for e in log]
    agent_events = [e for e in engine.store.events(pid) if e["kind"] == "agent"]
    assert agent_events and all(json.loads(e["data"])["provider"] == which for e in agent_events if e["data"])


def test_gemini_never_gets_a_shell_and_writes_files_only_in_design(tmp_path, baseline, fake):
    fake()
    engine, pid = run(tmp_path, baseline, "gemini")
    for e in fake.calls():
        excluded = set(e["settings"]["tools"]["exclude"])
        assert "run_shell_command" in excluded
        assert ({"write_file", "replace"} <= excluded) == (e["phase"] != "design")
        assert e["settings"]["mcp"]["allowed"] == ["autoresearch"]
        assert "--approval-mode" in e["argv"] and "--extensions" in e["argv"]
    assert not list((tmp_path / "home").rglob("gemini-*.json")), "settings files holding tokens are removed"


@pytest.mark.parametrize("which", ["codex", "gemini"])
def test_a_sign_in_prompt_or_usage_limit_pauses_the_project(tmp_path, baseline, fake, which):
    for mode in ("auth", "limit"):
        fake(mode)
        engine, pid = run(tmp_path / mode, baseline, which)
        assert engine.errors == []
        assert engine._paused and ("sign in" in engine._paused or "unavailable" in engine._paused), engine._paused
        assert all(n.status != Status.CLOSED for n in engine.store.nodes(pid))


def test_codex_sandboxes_its_own_commands_with_our_limits(tmp_path):
    # A ChatGPT Enterprise workspace can force Codex's own sandbox, which can't nest inside sandbox-exec, so
    # Codex gets a permissions profile instead: no reads of the data folder or credentials, writes only in Design.
    home = tmp_path / "home"
    tree = home / "projects" / "p" / "worktrees" / "H1"
    agent = CodexAgent(data=home, model="gpt-x")
    assert agent.own_sandbox
    from autoresearch.agents import Context
    from autoresearch.models import Phase
    ctx = Context.__new__(Context)
    ctx.worktree = tree
    argv, _, stdin = agent.argv(Phase.DESIGN, ctx, "Phase: design", "http://127.0.0.1:1/mcp", "t")
    assert "--dangerously-bypass-approvals-and-sandbox" not in argv and "-s" not in argv and argv[-1] == "-"
    assert "--ignore-user-config" in argv and ["-m", "gpt-x"] == argv[argv.index("-m"):argv.index("-m") + 2]
    for feature in ("browser_use", "computer_use", "apps"):
        assert feature in argv
    rules = next(a for a in argv if a.startswith("permissions.pastoral.filesystem="))
    assert f'"{home.resolve()}"="deny"' in rules and f'"{tree.resolve()}"="write"' in rules
    assert '".ssh"' not in rules and str(Path.home() / ".config/gcloud") in rules
    assert 'default_permissions="pastoral"' in argv and "permissions.pastoral.network.enabled=false" in argv
    read_only = agent.argv(Phase.ANALYZE, ctx, "Phase: analyze", "http://127.0.0.1:1/mcp", "t")[0]
    assert f'"{tree.resolve()}"="read"' in next(a for a in read_only if a.startswith("permissions.pastoral.filesystem="))
    assert stdin.decode().startswith("You are a research agent")
    # exec mode can't prompt, so unapproved MCP calls are cancelled; the platform's tools are pre-approved
    assert 'mcp_servers.autoresearch.default_tools_approval_mode="approve"' in argv


def test_codex_blocking_the_platform_tools_is_a_failure_not_an_empty_success(tmp_path):
    agent = CodexAgent(data=tmp_path)
    state = {"text": "", "turns": 0, "error": None}
    agent.on_event({"type": "item.completed", "item": {
        "type": "mcp_tool_call", "server": "autoresearch", "tool": "propose_hypothesis", "status": "failed",
        "error": {"message": "MCP tool call cancelled: interactive approval is unavailable in exec mode"}}}, state)
    agent.on_event({"type": "turn.completed", "usage": {}}, state)
    ok, _ = agent.outcome(state)
    assert not ok and "approval" in state["error"]


# -- the sandbox ----------------------------------------------------------------------------


@pytest.mark.skipif(not sandbox_available(), reason="sandbox-exec isn't available here")
def test_the_sandbox_hides_the_data_folder_but_the_working_tree(tmp_path):
    data = tmp_path / "data"
    wt, agent_dir, secret = data / "projects" / "p" / "worktrees" / "H1", data / "projects" / "p" / "agents" / "H1", \
        data / "secrets.json"
    for d in (wt, agent_dir):
        d.mkdir(parents=True)
    secret.write_text("{}")
    (wt / "code.py").write_text("x = 1\n")

    def sh(cmd, write_worktree):
        prof = sandbox_profile(data=data, worktree=wt, agent_dir=agent_dir, auth_dirs=[], write_worktree=write_worktree)
        return subprocess.run(["sandbox-exec", "-p", prof, "/bin/sh", "-c", cmd], capture_output=True).returncode

    assert sh(f"cat '{secret}'", True) != 0
    assert sh(f"cat '{wt / 'code.py'}'", False) == 0
    assert sh(f"touch '{wt / 'new.py'}'", False) != 0
    assert sh(f"touch '{wt / 'new.py'}'", True) == 0
    assert sh(f"touch '{agent_dir / 'notes'}'", False) == 0
    assert sh(f"touch '{data / 'planted'}'", True) != 0


# -- providers, settings and the API --------------------------------------------------------


def test_settings_are_validated_and_saved(tmp_path):
    providers.save_settings(tmp_path, "gemini", {"project": "my-proj-123", "model": "gemini-3-pro"})
    assert providers.load_settings(tmp_path)["gemini"] == {"project": "my-proj-123", "model": "gemini-3-pro"}
    providers.save_settings(tmp_path, "gemini", {"model": ""})
    assert providers.load_settings(tmp_path)["gemini"] == {"project": "my-proj-123"}
    with pytest.raises(ValueError, match="project ID"):
        providers.save_settings(tmp_path, "gemini", {"project": "Bad Project!"})
    with pytest.raises(ValueError, match="no setting"):
        providers.save_settings(tmp_path, "codex", {"project": "x"})


def test_projects_choose_and_switch_their_provider_through_the_api(tmp_path, baseline, monkeypatch):
    from starlette.testclient import TestClient

    from autoresearch.server import Service, create_app
    monkeypatch.setattr(providers, "status", lambda home: {"codex": {"signed_in": True}})
    service = Service(tmp_path / "home")
    client = TestClient(create_app(service, "t"))
    h = {"Authorization": "Bearer t"}
    r = client.post("/api/projects", headers=h, json={"name": "p", "baseline": str(baseline), "question": "q?",
                                                      "budget": 1, "agent": "gemini", "start": False,
                                                      "contract": {"metrics": [{"name": "loss", "direction": "min",
                                                                                "min_effect": 0.01}]}})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert r.json()["agent"] == "gemini"
    assert type(service.agent_for(pid)).__name__ == "GeminiAgent"
    r = client.post(f"/api/projects/{pid}/agent", headers=h, json={"agent": "codex"})
    assert r.json()["agent"] == "codex" and type(service.agent_for(pid)).__name__ == "CodexAgent"
    assert client.post(f"/api/projects/{pid}/agent", headers=h, json={"agent": "gpt"}).status_code == 400
    assert client.get("/api/agents", headers=h).json() == {"codex": {"signed_in": True}}
    r = client.post("/api/agents/gemini", headers=h, json={"project": "my-proj-123"})
    assert r.status_code == 200
    assert providers.load_settings(service.home)["gemini"] == {"project": "my-proj-123"}
