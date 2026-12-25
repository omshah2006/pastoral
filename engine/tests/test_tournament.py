"""The hypothesis tournament, sending broken confirmations back for repair, reopening, and literature search.

* Pairwise judgments rate waiting hypotheses (Elo); the best-rated one with enough matches is staffed next.
* Newcomers play first, their first match within their own direction; the queue stays bounded.
* A supported hypothesis whose confirmation runs break goes back to an agent as a repair, starting from its code.
* A hypothesis closed that way can be reopened and merged.
* Semantic Scholar is searched by the engine, with the key kept out of agents' reach.
"""

import asyncio
import json
import os

import pytest

from autoresearch import literature, tournament
from autoresearch.agents import Move, ScriptedAgent, ScriptedQuestion, ToolError
from autoresearch.engine import Engine
from autoresearch.jobs import FunctionBackend
from autoresearch.models import NodeKind, Status
from autoresearch.views import queue
from test_checks import OPEN, QUESTION, world
from test_correctness import own


def node(i, elo=1200.0, matches=0, direction=None, score=1.0):
    from autoresearch.models import Node

    return Node(id=i, project_id=1, kind="hypothesis", label=f"H{i}", parent_id=None, origin="hypothesize",
                text=f"claim {i}", hypothesis_type="improvement", normalized=f"claim {i}", phase="design",
                status="queued", reason=None, relevance=0.5, decisiveness=0.5, est_cost=1.0, score=score,
                rank_override=None, duplicate_of=None, branch=None, baseline_commit=None, prereg_commit=None,
                treatment_commit=None, seeds_used=0, verdict=None, discovery=None, replication=None, analysis=None,
                agent_session=None, created_at="", updated_at="", direction_id=direction, elo=elo, matches=matches)


def test_elo_updates_and_pairing():
    a, b = tournament.update(1200, 1200, 1.0)
    assert (a, b) == (1216, 1184)
    a, b = tournament.update(1400, 1200, 0.0)  # an upset moves ratings further
    assert a < 1400 - 16 and b > 1200 + 16
    assert tournament.update(1300, 1300, 0.5) == (1300, 1300)

    # Newcomers play first: each gets MIN_MATCHES, the first within its own direction, never a pair twice.
    cands = [node(1, 1300, 4, direction=1), node(2, 1250, 3, direction=2), node(3, direction=1), node(4, direction=2)]
    pairs = tournament.pairings(cands, played=[(1, 2)], n=6)
    keys = [frozenset((x.id, y.id)) for x, y in pairs]
    assert len(keys) == len(set(keys)) and len(pairs) <= 6
    first3 = next(p for p in pairs if 3 in (p[0].id, p[1].id))
    assert {first3[0].direction_id, first3[1].direction_id} == {1}  # proximity: same direction first
    games = {c.id: sum(c.id in (x.id, y.id) for x, y in pairs) for c in cands}
    assert games[3] >= tournament.MIN_MATCHES and games[4] >= tournament.MIN_MATCHES
    assert tournament.pairings([node(1)], played=[]) == []

    assert tournament.needs_round(cands) and not tournament.needs_round([node(1, matches=2), node(2, matches=2)])
    ranked = tournament.staffable([node(1, 1250, 2), node(2, 1300, 1), node(3, 1210, 3)])
    assert [n.id for n in ranked] == [1, 3]  # H2 hasn't played enough to be trusted
    # Only trusted ratings are set aside, lowest first, and only beyond the cap.
    many = [node(i, 1200 - i, matches=3 if i != 5 else 1) for i in range(1, 7)]
    assert [n.id for n in tournament.to_set_aside(many, cap=4)] == [6]  # H5 is beyond the cap but barely judged
    assert tournament.to_set_aside(many, cap=6) == []
    # Winners are never set aside to make room for newcomers nobody has judged (the first live round did that).
    rated = [node(1, 1232, 2), node(2, 1230, 2), node(3, 1167, 2)] + [node(i) for i in range(4, 20)]
    assert [n.id for n in tournament.to_set_aside(rated, cap=12)] == [3]


PREFERENCE = ["The bound of 6 always holds", "The bound of 5 always holds", "The bound of 7 always holds",
              "The bound of 8 always holds"]


def by_preference(a, b):
    ra, rb = PREFERENCE.index(a["claim"]), PREFERENCE.index(b["claim"])
    return "a" if ra < rb else "b"


def staffed(engine, pid):
    return [e["message"].split()[0] for e in engine.store.events(pid) if e["kind"] == "staffed"]


def test_the_tournament_decides_what_runs_first(tmp_path, repo):
    hyps = [own(f"H{i}", claim, {"bound": int(claim.split()[3])}) for i, claim in
            enumerate(reversed(PREFERENCE), 1)]  # proposed worst first, so estimates alone would get it wrong
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, hyps)], judge=by_preference,
                          novelty={c: ("new", "Nothing turned up.", []) for c in PREFERENCE})
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(world), tournament=True)
    pid = engine.create_project("open", baseline=repo, contract=OPEN, question=QUESTION, budget=1)
    asyncio.run(asyncio.wait_for(engine.run(pid), 120))
    assert engine.errors == []
    store = engine.store
    by_label = {n.label: n for n in store.nodes(pid)}
    [round_node] = [n for n in by_label.values() if n.origin == "tournament"]
    order = [label for label in staffed(engine, pid) if label.startswith("H")]
    claims = [by_label[label].text for label in order]
    assert claims == PREFERENCE  # the judge's order, not the proposal order
    assert staffed(engine, pid)[:2] == ["Q1", round_node.label]  # ideas, then a round, then the best idea
    matches = store.matches(pid)
    assert matches and all(m["round_id"] == round_node.id for m in matches)
    best = next(n for n in by_label.values() if n.text == PREFERENCE[0])
    assert best.elo == max(n.elo for n in by_label.values() if n.kind == NodeKind.HYPOTHESIS)
    assert any(e["kind"] == "match" for e in store.events(pid))
    ledger = engine.ledger(engine.runtime(pid))
    assert any("tournament" in e for e in ledger if e.get("label", "").startswith("H"))


def test_the_queue_stays_bounded(tmp_path, repo, monkeypatch):
    monkeypatch.setattr(tournament, "MIN_CAP", 2)
    monkeypatch.setattr(tournament, "CAP_PER_AGENT", 1)
    monkeypatch.setattr(tournament, "TRUSTED_MATCHES", 2)
    hyps = [own(f"H{i}", claim, {"bound": int(claim.split()[3])}) for i, claim in enumerate(PREFERENCE, 1)]
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, hyps)], judge=by_preference,
                          novelty={c: ("new", "Nothing turned up.", []) for c in PREFERENCE})
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(world), tournament=True)
    pid = engine.create_project("open", baseline=repo, contract=OPEN, question=QUESTION, budget=1)
    asyncio.run(asyncio.wait_for(engine.run(pid), 120))
    assert engine.errors == []
    parked = {n.text for n in engine.store.nodes(pid, kind=NodeKind.HYPOTHESIS) if n.status == Status.PARKED}
    assert parked == set(PREFERENCE[2:])  # the two lowest-rated, beyond a cap of 2
    reasons = [n.reason for n in engine.store.nodes(pid, kind=NodeKind.HYPOTHESIS) if n.status == Status.PARKED]
    assert all(r.startswith("retired: lost the tournament") for r in reasons)
    items = queue(engine.store, pid)  # the queue view reads ratings once a tournament has played
    assert all(i["status"] == "queued" for i in items)


def test_judging_checks_the_pairs_and_sets_aside_a_fatal_flaw(tmp_path, repo):
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, [])])
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(world), tournament=True)
    pid = engine.create_project("open", baseline=repo, contract=OPEN, question=QUESTION, budget=1)
    rt = engine.runtime(pid)
    a, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="claim a")
    b, _ = engine.propose(rt, parent_id=None, kind=NodeKind.HYPOTHESIS, origin="hypothesize", text="claim b")
    q, _ = engine.propose(rt, parent_id=None, kind=NodeKind.QUESTION, origin="tournament", text="round")
    with pytest.raises(ToolError, match="isn't one of this round's matches"):
        engine.record_match(rt, q.id, a.label, b.label, a.label, "a is better because of reasons")
    engine._rounds[q.id] = [(a.id, b.id)]
    with pytest.raises(ToolError, match="rationale"):
        engine.record_match(rt, q.id, a.label, b.label, a.label, "short")
    out = engine.record_match(rt, q.id, a.label, b.label, a.label, "a is testable here and b rests on a false premise",
                              {b.label: "its premise contradicts F1", a.label: "ignored: the winner stays"})
    assert out["set_aside"] == [b.label]
    assert engine.store.node(a.id).status == Status.QUEUED and engine.store.node(a.id).elo == 1216
    assert engine.store.node(b.id).status == Status.PARKED
    with pytest.raises(ToolError, match="already judged"):
        engine.record_match(rt, q.id, a.label, b.label, "tie", "a second look at the same pair, again")


CRASH = {"on": False}


def flaky(read, seed, split):
    if CRASH["on"] and split != "val":  # confirmation runs on held-back data break; discovery runs are fine
        raise RuntimeError("timed out after 3600s")
    return world(read, seed, split)


TRIALS = [own("H1", "The bound of 20 always holds", {"bound": 20}, expected=(0.0, 1.0), moves=[
    Move("refine", own("H1", "The bound of 5 always holds", {"bound": 5}, expected=(0.0, 1.0)),
         reason="20 fails on every third seed; try 5")])]
LABELS = {"The bound of 5 always holds": ("new", "No prior bound on this quantity turned up.", [])}


def test_broken_confirmation_runs_go_back_for_repair(tmp_path, repo, monkeypatch):
    CRASH["on"] = True
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, TRIALS)], novelty=LABELS)
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(flaky))

    seen = []
    original = engine._send_back

    def once(rt, node, problem, **kw):
        CRASH["on"] = False  # the repair's own runs work
        seen.append(problem)
        return original(rt, node, problem, **kw)

    monkeypatch.setattr(engine, "_send_back", once)
    pid = engine.create_project("open", baseline=repo, contract=OPEN, question=QUESTION, budget=1)
    asyncio.run(asyncio.wait_for(engine.run(pid), 120))
    assert engine.errors == []
    hs = {n.label: n for n in engine.store.nodes(pid, kind=NodeKind.HYPOTHESIS)}
    h1, h2 = hs["H1"], hs["H2"]
    assert h1.status == Status.CLOSED and "sent back to an agent as H2" in h1.reason
    assert "replication runs failed" in seen[0] and "timed out" in seen[0]
    assert h2.origin == "repair" and h2.parent_id == h1.id and h2.start_commit
    rt = engine.runtime(pid)
    assert rt.repo.rev("refs/autoresearch/candidates/H1") == h2.start_commit  # it started from H1's code on main
    assert h2.status == Status.MERGED  # the repair ran its trials and its confirmation held
    ctx = engine._context(rt, h2)
    assert ctx.repair["from"] == "H1" and "timed out" in ctx.repair["problem"]
    from autoresearch.models import Phase
    from autoresearch.prompts import phase_message
    assert "This is a repair of H1" in phase_message(Phase.DESIGN, ctx)


def test_a_closed_hypothesis_can_be_reopened(tmp_path, repo, monkeypatch):
    CRASH["on"] = True
    agent = ScriptedAgent([ScriptedQuestion(QUESTION, TRIALS)], novelty=LABELS)
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=FunctionBackend(flaky))

    def close_only(rt, node, problem, **kw):  # the old rule: close it
        engine.store.update_node(node.id, status=Status.CLOSED, reason=problem)

    monkeypatch.setattr(engine, "_send_back", close_only)
    pid = engine.create_project("open", baseline=repo, contract=OPEN, question=QUESTION, budget=1)
    asyncio.run(asyncio.wait_for(engine.run(pid), 120))
    h1 = engine.store.node_by_label(pid, "H1")
    assert h1.status == Status.CLOSED and h1.reason.startswith("replication runs failed")
    with pytest.raises(Exception, match="isn't a closed hypothesis"):
        engine.reopen(pid, "Q1")
    CRASH["on"] = False
    engine.reopen(pid, "H1")
    assert engine.store.node(h1.id).status == Status.AWAITING_MERGE
    staffed_before = len(staffed(engine, pid))
    asyncio.run(asyncio.wait_for(engine.run(pid, restart=False, agents=False), 120))  # merges only
    assert engine.errors == []
    assert engine.store.node(h1.id).status == Status.MERGED
    assert len(staffed(engine, pid)) == staffed_before  # no agent started
    assert engine.store.last_event(pid)["kind"] == "held"  # and the project is still paused
    assert [f.claim for f in engine.store.findings(pid)] == ["The bound of 5 always holds"]


class FakeHttp:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, params, headers))

        class R:
            status_code = 200
            text = ""

            @staticmethod
            def json():
                if url.endswith("/citations"):
                    return {"data": [{"citingPaper": {"paperId": "p2", "title": "Newer", "year": 2026}}]}
                return {"data": [{"paperId": "p1", "title": "Minimum overlap", "year": 2022,
                                  "authors": [{"name": f"A{i}"} for i in range(6)], "citationCount": 12,
                                  "externalIds": {"ArXiv": "2201.05704"}, "abstract": "x" * 900}]}
        return R()


def test_semantic_scholar_search_keeps_the_key_in_the_engine(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    literature.save_key(home, "s2k-test")
    assert oct(os.stat(home / "secrets.json").st_mode & 0o777) == "0o600"
    http = FakeHttp()
    s2 = literature.SemanticScholar(home, http=http, min_interval=0)
    [p] = asyncio.run(s2.search("erdos minimum overlap", limit=3, year="2020-"))
    assert p["url"] == "https://arxiv.org/abs/2201.05704" and p["authors"].endswith("et al.")
    assert len(p["summary"]) <= literature.ABSTRACT_CHARS + 1
    url, params, headers = http.calls[0]
    assert url.endswith("/paper/search") and params["year"] == "2020-" and headers == {"x-api-key": "s2k-test"}
    [c] = asyncio.run(s2.links("p1", direction="citations"))
    assert c["title"] == "Newer"
    with pytest.raises(literature.LiteratureError):
        asyncio.run(s2.links("p1", direction="sideways"))
    literature.save_key(home, None)
    assert not s2.configured


def test_literature_and_reopen_api(tmp_path):
    from starlette.testclient import TestClient

    from autoresearch.server import Service, create_app

    auth = {"Authorization": "Bearer t"}
    with TestClient(create_app(Service(tmp_path), "t")) as c:
        assert c.get("/api/literature", headers=auth).json() == {"semantic_scholar": False}
        assert c.post("/api/literature", json={"semantic_scholar_key": "k"}, headers=auth).json() == \
            {"semantic_scholar": True}
        assert json.loads((tmp_path / "secrets.json").read_text()) == {"semantic_scholar_key": "k"}
        assert c.post("/api/literature", json={"semantic_scholar_key": 3}, headers=auth).status_code == 400


# -- far ideas: some agents stay on ideas that build on no finding ---------------------------------------------


def test_about_one_agent_in_three_works_on_a_far_idea():
    from dataclasses import replace

    from autoresearch import scheduler

    assert [scheduler.far_slots(b) for b in (1, 2, 3, 4, 5, 6)] == [0, 1, 1, 1, 2, 2]
    near_best = replace(node(1, elo=1300, matches=3), builds_on='["F1"]')
    near_next = replace(node(2, elo=1250, matches=3), builds_on='["F1", "F2"]')
    far = node(3, elo=1180, matches=3)  # rated lower, but builds on no finding
    assert far.far and not near_best.far
    ranked = tournament.staffable([near_best, near_next, far])
    assert ranked[0] is near_best
    pick = Engine._with_far_share
    assert pick([near_best, near_next, far], ranked, budget=2) is far  # no far idea running: it gets the slot
    running_far = replace(node(4, matches=3), status="active")
    assert pick([running_far, near_best, near_next, far], ranked, budget=2) is near_best  # quota met
    assert pick([near_best, near_next, far], ranked, budget=1) is near_best  # one agent: always the best
    evolved = replace(node(5), origin="evolve")
    surprise = replace(node(6), origin="surprise")  # a surprise grows out of a result, so it isn't far
    assert evolved.far and not surprise.far


def test_builds_on_must_name_real_findings(tmp_path, repo):
    engine = Engine(tmp_path / "home", agents=lambda: None, backend=FunctionBackend(world), tournament=True)
    pid = engine.create_project("open", baseline=repo, contract=OPEN, question=QUESTION, budget=2)
    assert engine._builds_on(pid, None) == [] and engine._builds_on(pid, []) == []
    with pytest.raises(ToolError, match="not a finding"):
        engine._builds_on(pid, ["F1"])
    with pytest.raises(ToolError, match="list of finding labels"):
        engine._builds_on(pid, "F1")
