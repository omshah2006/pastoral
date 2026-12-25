"""The lead: a conversation that writes the brief, Start, and the project's chat afterwards."""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from autoresearch import lead
from autoresearch.agents import AgentUnavailable
from autoresearch.contract import Contract
from autoresearch.engine import Engine
from autoresearch.lead import ClaudeLead, Reply, ScriptedLead, clean_field, missing
from autoresearch.server import Service, create_app

TOKEN = "test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
FAKE = Path(__file__).with_name("fake_lead.py")

IDEA = "Find something new that extends the Platonic Representation Hypothesis."
DRAFTED = {
    "name": "platonic",
    "question": "Does cross-model representational alignment depend on which inputs it is measured on?",
    "background": "Huh et al. (2024) report that representations of different models converge as models scale.",
    "sources": [{"title": "The Platonic Representation Hypothesis", "url": "https://arxiv.org/abs/2405.07987",
                 "note": "Mutual nearest-neighbour alignment between models rises with scale."},
                {"title": "A survey without a note", "url": ""}],
    "directions": [{"name": "input dependence", "description": "Where alignment changes with the inputs."},
                   {"name": "metric soundness", "description": "Whether the alignment measure is sound."},
                   {"name": "scale", "description": "How alignment grows with model size."}],
    "open_items": ["Which Python environment has torch and transformers?"],
}


def wait_reply(client: TestClient, path: str, timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = client.get(path, headers=AUTH).json()
        if not view["busy"]:
            return view
        time.sleep(0.05)
    raise AssertionError("the lead is still replying")


def roles(view: dict) -> list[str]:
    return [m["role"] for m in view["messages"]]


# -- the brief ---------------------------------------------------------------------------


def test_brief_fields_are_checked_with_messages_a_person_can_act_on(tmp_path):
    with pytest.raises(ValueError, match="letters, digits"):
        clean_field("name", "../escape")
    with pytest.raises(ValueError, match="absolute path"):
        clean_field("baseline", "relative/folder")
    with pytest.raises(ValueError, match="no folder at"):
        clean_field("heldout", str(tmp_path / "missing"))
    with pytest.raises(ValueError, match="no program at"):
        clean_field("python", str(tmp_path))
    with pytest.raises(ValueError, match="both 'Scale'"):
        clean_field("directions", [{"name": "scale", "description": ""}, {"name": "Scale", "description": "again"}])
    with pytest.raises(ValueError, match="direction must be"):
        clean_field("target", [{"name": "loss", "direction": "down", "min_effect": 0.1}])
    with pytest.raises(ValueError, match="unknown check kinds"):
        clean_field("checks", ["vibes"])
    with pytest.raises(ValueError, match="has no field"):
        clean_field("contract", {})
    assert clean_field("python", sys.executable) == sys.executable
    assert clean_field("budget", 3) == 3


def test_missing_says_what_start_needs(tmp_path):
    brief = dict(lead.DEFAULTS)
    assert missing(brief) == ["a project name", "the research question"]
    brief |= {"name": "p", "question": "q"}
    assert missing(brief) == []  # open-ended with no code yet: the platform starts a skeleton
    brief["target"] = [{"name": "loss", "direction": "min", "min_effect": 0.01, "description": ""}]
    assert any("baseline code" in m for m in missing(brief))
    (tmp_path / "code").mkdir()
    brief["baseline"] = str(tmp_path / "code")
    assert any("run manifest" in m for m in missing(brief))
    brief |= {"target": [], "checks": ["improvement"]}
    assert any("standard of evidence" in m for m in missing(brief))


# -- over the API, with a scripted lead ------------------------------------------------------------


def service_with(tmp_path, script):
    scripted = ScriptedLead(script)
    service = Service(tmp_path / "home", lead=lambda: scripted)
    kicked: list[int] = []
    service.leads.kick = kicked.append  # don't start research agents in these tests
    return service, scripted, kicked


def test_a_conversation_becomes_a_project_at_start(tmp_path):
    service, scripted, kicked = service_with(tmp_path, [
        ([("update_brief", DRAFTED), ("brief", {})], "I drafted a brief. {results}"),
        ([("update_brief", {"open_items": []})], "Noted, two agents is fine."),
        ([("brief", {}), ("update_brief", {"budget": 4}), ("open_direction", {"name": "tokenizers",
                                                                               "description": "Does the tokenizer matter?"}),
          ("ask_question", {"question": "Is alignment driven by shared tokenizers?"})], "Opened D4 and asked. {results}"),
    ])
    with TestClient(create_app(service, TOKEN)) as c:
        r = c.post("/api/drafts", json={"text": IDEA}, headers=AUTH)
        assert r.status_code == 200, r.text
        did = r.json()["id"]
        view = wait_reply(c, f"/api/drafts/{did}")
        assert roles(view) == ["user", "lead"]
        assert view["brief"]["question"] == DRAFTED["question"] and len(view["brief"]["directions"]) == 3
        assert view["missing"] == []
        assert view["messages"][1]["data"]["tools"] == ["update_brief", "brief"]
        assert '"missing_for_start": []' in view["messages"][1]["text"]
        assert scripted.turns[0].session_id is None and scripted.turns[0].prompt == IDEA
        assert [d["name"] for d in c.get("/api/drafts", headers=AUTH).json()] == ["platonic"]

        # The user edits the brief directly; the lead hears about it with the next message.
        r = c.post(f"/api/drafts/{did}/brief", json={"budget": 1}, headers=AUTH)
        assert r.status_code == 200 and r.json()["brief"]["budget"] == 1
        assert c.post(f"/api/drafts/{did}/brief", json={"name": "bad name"}, headers=AUTH).status_code == 400
        c.post(f"/api/drafts/{did}/messages", json={"text": "Use the defaults."}, headers=AUTH)
        view = wait_reply(c, f"/api/drafts/{did}")
        assert roles(view) == ["user", "lead", "note", "user", "lead"]
        assert scripted.turns[1].prompt == "[Platform note: You edited the brief: budget.]\n\nUse the defaults."
        assert scripted.turns[1].session_id == f"session-{did}"  # the lead's session is resumed

        r = c.post(f"/api/drafts/{did}/start", json={"run": False}, headers=AUTH)
        assert r.status_code == 200, r.text
        pid = r.json()["id"]
        assert c.post(f"/api/drafts/{did}/start", json={"run": False}, headers=AUTH).status_code == 400
        assert c.post(f"/api/drafts/{did}/brief", json={"budget": 2}, headers=AUTH).status_code == 400
        assert c.get("/api/drafts", headers=AUTH).json() == []  # started drafts leave the list

        state = c.get(f"/api/projects/{pid}", headers=AUTH).json()
        assert [(d["label"], d["name"]) for d in state["directions"]] == [
            ("D1", "input dependence"), ("D2", "metric soundness"), ("D3", "scale")]
        assert state["project"]["contract"]["has_target"] is False
        engine = Engine(service.home, agents=lambda: None)  # a look from this thread; the service's is on its own
        rt = engine.runtime(pid)
        assert sorted(p.name for p in rt.repo.path.iterdir() if not p.name.startswith(".")) == [
            "README.md", "config.json", "experiment.py", "run.py"]
        assert [c_["citation"] for c_ in engine.store.claims(pid)] == [
            "The Platonic Representation Hypothesis (https://arxiv.org/abs/2405.07987)"]  # only sources with notes
        root = next(n for n in engine.store.nodes(pid) if n.origin == "root")
        assert "converge as models scale" in engine._context(rt, root).background  # research agents read it

        # After Start the conversation is the project's chat.
        view = c.get(f"/api/projects/{pid}/chat", headers=AUTH).json()
        assert view["id"] == did and view["project_id"] == pid and view["messages"][-1]["role"] == "note"
        c.post(f"/api/projects/{pid}/chat", json={"text": "Add a direction on tokenizers."}, headers=AUTH)
        view = wait_reply(c, f"/api/projects/{pid}/chat")
        assert scripted.turns[2].prompt.startswith("[Platform note: Started platonic.")
        reply = view["messages"][-1]["text"]
        assert "update_brief is not available after Start" in reply
        assert "D4 opened: tokenizers" in reply and "queued as Q" in reply
        directions = engine.store.directions(pid)
        assert (directions[-1].label, directions[-1].origin) == ("D4", "user")
        assert kicked == [pid, pid]  # opening a direction and asking both get the loop going


def test_the_lead_answers_one_message_at_a_time(tmp_path):
    class Slow:
        async def reply(self, turn, tools, activity):
            activity("Searching the web: platonic representation")
            await asyncio.sleep(0.5)
            return Reply("done", "s")

    service = Service(tmp_path / "home", lead=Slow)
    with TestClient(create_app(service, TOKEN)) as c:
        did = c.post("/api/drafts", json={"text": "hello"}, headers=AUTH).json()["id"]
        r = c.post(f"/api/drafts/{did}/messages", json={"text": "again"}, headers=AUTH)
        assert r.status_code == 409
        assert c.get(f"/api/drafts/{did}", headers=AUTH).json()["activity"] == "Searching the web: platonic representation"
        assert c.post(f"/api/drafts/{did}/start", headers=AUTH).status_code in (400, 409)
        assert roles(wait_reply(c, f"/api/drafts/{did}")) == ["user", "lead"]


def test_an_unavailable_claude_becomes_a_note_and_the_message_can_be_sent_again(tmp_path):
    class Down:
        async def reply(self, turn, tools, activity):
            raise AgentUnavailable("Claude is unavailable: usage limit reached")

    service = Service(tmp_path / "home", lead=Down)
    with TestClient(create_app(service, TOKEN)) as c:
        did = c.post("/api/drafts", json={"text": "hello"}, headers=AUTH).json()["id"]
        view = wait_reply(c, f"/api/drafts/{did}")
        assert roles(view) == ["user", "note"] and "usage limit" in view["messages"][1]["text"]
        assert c.post(f"/api/drafts/{did}/messages", json={"text": "again"}, headers=AUTH).status_code == 200
        assert c.delete(f"/api/drafts/{did}", headers=AUTH).status_code == 200
        assert c.get(f"/api/drafts/{did}", headers=AUTH).status_code == 404


def test_a_form_made_project_gets_a_chat_when_first_opened(tmp_path):
    service, scripted, kicked = service_with(tmp_path, [])
    with TestClient(create_app(service, TOKEN)) as c:
        pid = c.post("/api/projects", json={"name": "toy", "example": "toy", "budget": 1, "start": False},
                     headers=AUTH).json()["id"]
        view = c.get(f"/api/projects/{pid}/chat", headers=AUTH).json()
        assert view["project_id"] == pid and roles(view) == ["note"]
        assert view["brief"]["name"] == "toy" and view["brief"]["target"][0]["name"] == "loss"
        assert c.get(f"/api/projects/{pid}/chat", headers=AUTH).json()["id"] == view["id"]  # one per project
        r = c.post(f"/api/projects/{pid}/directions", json={"name": "regularization", "description": "L2"},
                   headers=AUTH)
        assert r.json() == {"label": "D1"}
        assert c.post(f"/api/projects/{pid}/directions/D1/retire", json={"reason": "done"},
                      headers=AUTH).json() == {"label": "D1"}
        r = c.post(f"/api/projects/{pid}/directions/D9/retire", json={}, headers=AUTH)
        assert (r.status_code, r.json()["error"]) == (400, "there is no direction 'D9'")
        wait_idle = time.monotonic() + 60
        while service.running(pid) and time.monotonic() < wait_idle:  # adding a direction started the toy run
            time.sleep(0.1)


# -- the lead as a Claude Code process (a fake one) ------------------------------------------------


def test_the_lead_runs_as_a_boxed_in_claude_session_with_web_tools(tmp_path, monkeypatch):
    log, plan = tmp_path / "lead.jsonl", tmp_path / "plan.json"
    code = tmp_path / "code"
    (code / ".autoresearch").mkdir(parents=True)
    (code / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "run.py"]}')
    plan.write_text(json.dumps([
        {"calls": [["update_brief", {"name": "p", "question": "q", "baseline": str(code)}],
                   ["project_status", {}]], "reply": "Drafted."},
        {"calls": [["brief", {}]], "reply": "Still here."},
    ]))
    monkeypatch.setenv("FAKE_LEAD_LOG", str(log))
    monkeypatch.setenv("FAKE_LEAD_PLAN", str(plan))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak")
    service = Service(tmp_path / "home", lead=lambda: ClaudeLead(command=[sys.executable, str(FAKE)]))
    with TestClient(create_app(service, TOKEN)) as c:
        did = c.post("/api/drafts", json={"text": IDEA}, headers=AUTH).json()["id"]
        view = wait_reply(c, f"/api/drafts/{did}")
        assert view["messages"][-1] == view["messages"][-1] | {"role": "lead", "text": "Drafted."}
        assert view["brief"]["baseline"] == str(code)
        c.post(f"/api/drafts/{did}/messages", json={"text": "more"}, headers=AUTH)
        wait_reply(c, f"/api/drafts/{did}")

    first, second = [json.loads(line) for line in log.read_text().splitlines()]
    argv = first["argv"]
    assert "--restricted" in argv and "--strict-mcp-config" in argv
    assert argv[argv.index("--tools") + 1] == "Read,Glob,Grep,WebSearch,WebFetch"
    assert argv[argv.index("--permission-prompts") + 1] == "none"
    assert "--append-system-prompt" in argv and "--add-dir" not in argv  # no baseline yet on the first message
    assert first["tools"] == ["brief", "update_brief"]  # project tools only after Start
    assert first["calls"][1][:2] == ["project_status", True]
    assert first["env_leaks"] == []
    assert Path(first["cwd"]).name == "work"
    assert second["resumed"] and second["session"] == first["session"]
    assert second["argv"][second["argv"].index("--add-dir") + 1] == str(code)  # it can read the code now
    assert "--append-system-prompt" not in second["argv"]
    assert not list((tmp_path / "home" / "drafts" / str(did) / "private").glob("mcp-*.json"))  # token file removed


def test_engine_alone_has_no_background_without_a_draft(tmp_path):
    from test_checks import QUESTION

    src = tmp_path / "baseline"
    (src / ".autoresearch").mkdir(parents=True)
    (src / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "run.py"]}')
    engine = Engine(tmp_path / "home", agents=lambda: None)
    pid = engine.create_project("p", baseline=src, contract=Contract(), question=QUESTION, budget=1)
    rt = engine.runtime(pid)
    root = engine.store.nodes(pid)[0]
    assert engine._context(rt, root).background == ""
