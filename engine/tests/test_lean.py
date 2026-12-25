"""Lean proofs: a check kind whose verdict Lean decides, and a tool agents use to check their math.

* A proof check locks the file, the theorem's name and its statement; it is deterministic and has no seeds.
* Lean runs on the engine's machine: supported only if the file compiles with no sorry, the theorem proves exactly
  the locked statement, and it uses only the standard axioms. A rejected proof is inconclusive, never refuted.
* Commands that run code at compile time are refused before Lean starts.
* The real-Lean test runs only where elan and the Mathlib project are installed.
"""

import asyncio
from pathlib import Path

import pytest

from autoresearch import views
from autoresearch.agents import ScriptedAgent, ScriptedHypothesis, ScriptedQuestion
from autoresearch.contract import Contract
from autoresearch.engine import Engine
from autoresearch.jobs import FunctionBackend
from autoresearch.lean import LeanChecker, LeanResult, bad_imports, forbidden
from autoresearch.models import Status, Verdict
from autoresearch.prereg import PreregistrationError, build
from autoresearch.statemachine import tools_for
from autoresearch.models import Phase

OPEN = Contract(discovery_seeds=5, seed_step=5, max_seeds=10, replication_seeds=5)
PROOF = {"kind": "proof", "file": "proofs/H1.lean", "theorem": "H1.main", "statement": "∀ n : ℕ, n + 0 = n"}
GOOD = "import Mathlib\nnamespace H1\ntheorem main (n : ℕ) : n + 0 = n := by simp\nend H1\n"


# -- pre-registration -----------------------------------------------------------------------


def test_a_proof_check_locks_file_theorem_and_statement():
    p = build({"claim": "adding zero changes nothing", "check": PROOF}, label="H1", contract=OPEN)
    assert (p.kind, p.evidence, p.seeds, p.metric, p.expected) == ("proof", "deterministic", 1, "proved", {})
    assert p.check == PROOF
    assert build({"claim": "c", "check": PROOF | {"statement": "  ∀ n : ℕ,\n  n + 0 = n "}}, label="H1",
                 contract=OPEN).check["statement"] == "∀ n : ℕ, n + 0 = n"
    for bad, match in [({"file": "proofs/H1.py"}, ".lean file"), ({"file": ".autoresearch/x.lean"}, ".lean file"),
                       ({"theorem": "1bad name"}, "Lean name"), ({"statement": "x := 1"}, "no proof"),
                       ({"statement": ""}, "Lean proposition"), ({"opens": ["ok", "no way"]}, "namespaces"),
                       ({"extra": 1}, "unknown fields")]:
        with pytest.raises(PreregistrationError, match=match):
            build({"claim": "c", "check": PROOF | bad}, label="H1", contract=OPEN)
    with pytest.raises(PreregistrationError, match="deterministic"):
        build({"claim": "c", "check": PROOF, "evidence": "statistical"}, label="H1", contract=OPEN)
    with pytest.raises(PreregistrationError, match="no numeric prediction"):
        build({"claim": "c", "check": PROOF, "expected": {"pass_rate": [1, 1]}}, label="H1", contract=OPEN)


def test_contracts_that_accept_computations_accept_proofs():
    assert "proof" in OPEN.allowed_checks
    assert Contract(checks=("comparison", "computation")).allowed_checks == ("comparison", "computation", "proof")
    assert "proof" not in Contract(checks=("comparison",)).allowed_checks


def test_code_that_runs_at_compile_time_is_refused():
    assert forbidden(GOOD) == []
    assert forbidden("#eval IO.println 1") == ["#eval", "IO."]
    assert forbidden("theorem t : 1 = 1 := by native_decide") == ["native_decide"]
    assert forbidden("set_option debug.skipKernelTC true") == ["skipKernelTC", "debug."]
    assert forbidden("theorem elaborate_thing : True := trivial") == []  # a word that merely contains 'elab'
    assert bad_imports("import Mathlib.Tactic\nimport Lean.Elab\n") == ["Lean.Elab"]
    checker = LeanChecker(Path("/nonexistent"))
    checker.available = lambda: True
    result = asyncio.run(checker.check(GOOD + "#eval 1\n"))
    assert not result.ok and "#eval" in result.summary


def test_lean_check_is_a_tool_in_design_analysis_and_conclusion():
    for phase in (Phase.DESIGN, Phase.ANALYZE, Phase.CONCLUDE):
        assert "lean_check" in tools_for(phase)
    assert "lean_check" not in tools_for(Phase.HYPOTHESIZE)


# -- the verdict ----------------------------------------------------------------------------


class FakeLean:
    """Accepts a file that contains 'by simp' and no 'sorry'; records what it was asked."""

    def __init__(self):
        self.calls = []

    async def check(self, source, *, name="Proof.lean", theorem=None, statement=None, opens=()):
        self.calls.append((name, theorem, statement, tuple(opens)))
        if "sorry" in source:
            return LeanResult(False, "the file compiles but uses sorry", ["H1.lean:3:8: warning: declaration uses "
                                                                          "`sorry`"], True)
        return LeanResult(True, f"{theorem} proves the pre-registered statement, using only standard axioms",
                          [], False, ["propext"])


def write(text):
    def edit(tree: Path):
        (tree / "proofs").mkdir(exist_ok=True)
        (tree / "proofs" / "H1.lean").write_text(text)
    return edit


def run(tmp_path, hypotheses):
    repo = tmp_path / "baseline"
    (repo / ".autoresearch").mkdir(parents=True)
    (repo / ".autoresearch" / "project.json").write_text('{"entrypoint": ["python", "run.py"]}')
    (repo / "config.json").write_text("{}\n")
    agent = ScriptedAgent([ScriptedQuestion("Is adding zero harmless?", hypotheses)])
    backend = FunctionBackend(lambda read, seed, split: {"pass": 1.0})
    engine = Engine(tmp_path / "home", agents=lambda: agent, backend=backend)
    engine.lean = FakeLean()
    pid = engine.create_project("open", baseline=repo, contract=OPEN, question="Is adding zero harmless?", budget=1)
    asyncio.run(engine.run(pid))
    assert engine.errors == []
    return engine, backend, pid


def test_a_proof_lean_accepts_is_supported_and_merged_without_any_runs(tmp_path):
    engine, backend, pid = run(tmp_path, [
        ScriptedHypothesis("Adding zero changes nothing", write(GOOD), check=PROOF, evidence="deterministic")])
    h1 = engine.store.node_by_label(pid, "H1")
    assert (h1.verdict, h1.status, h1.seeds_used) == (Verdict.SUPPORTED, Status.MERGED, 0)
    assert engine.lean.calls == [("proofs/H1.lean", "H1.main", "∀ n : ℕ, n + 0 = n", ())]
    assert backend.specs == [] or all(s.commit != h1.treatment_commit for s in backend.specs)
    detail = views.node_detail(engine.store, pid, "H1")
    assert detail["check"]["kind"] == "proof"
    assert "Lean accepted the proof" in [e for e in engine.store.events(pid) if e["kind"] == "verdict"][0]["message"]
    repo = engine.runtime(pid).repo
    assert repo.show_file("main", "proofs/H1.lean") == GOOD  # the proof joins main with the finding


def test_a_proof_lean_rejects_is_inconclusive_with_leans_messages(tmp_path):
    engine, _, pid = run(tmp_path, [
        ScriptedHypothesis("Adding zero changes nothing", write(GOOD.replace("by simp", "sorry")), check=PROOF,
                           evidence="deterministic")])
    h1 = engine.store.node_by_label(pid, "H1")
    assert h1.verdict == Verdict.INCONCLUSIVE and h1.status != Status.MERGED
    verdict = [e for e in engine.store.events(pid) if e["kind"] == "verdict"][0]["message"]
    assert "Lean didn't accept the proof: the file compiles but uses sorry" in verdict
    assert "declaration uses `sorry`" in verdict


def test_a_proof_file_that_was_never_committed_is_inconclusive(tmp_path):
    engine, _, pid = run(tmp_path, [
        ScriptedHypothesis("Adding zero changes nothing", lambda tree: (tree / "notes.md").write_text("later"),
                           check=PROOF, evidence="deterministic")])
    h1 = engine.store.node_by_label(pid, "H1")
    assert h1.verdict == Verdict.INCONCLUSIVE
    assert engine.lean.calls == []


# -- real Lean ------------------------------------------------------------------------------

HOME = Path.home() / "Library" / "Application Support" / "Autoresearch"
REAL = LeanChecker(HOME / "lean" / "mathproj", hidden=HOME)


@pytest.mark.skipif(not REAL.available(), reason="Lean and the Mathlib project aren't installed")
def test_real_lean_accepts_a_proof_and_rejects_a_wrong_statement_or_an_axiom():
    async def go():
        ok = await REAL.check(GOOD, theorem="H1.main", statement="∀ n : ℕ, n + 0 = n")
        wrong = await REAL.check(GOOD, theorem="H1.main", statement="∀ n : ℕ, n + 1 = n")
        cheat = await REAL.check(GOOD + "axiom cheat : False\ntheorem H1.bad : 1 = 2 := cheat.elim\n",
                                 theorem="H1.bad", statement="1 = 2")
        return ok, wrong, cheat
    ok, wrong, cheat = asyncio.run(go())
    assert ok.ok and set(ok.axioms) <= {"propext", "Classical.choice", "Quot.sound"}
    assert not wrong.ok and "doesn't prove the pre-registered statement" in wrong.summary
    assert not cheat.ok and "cheat" in cheat.summary
