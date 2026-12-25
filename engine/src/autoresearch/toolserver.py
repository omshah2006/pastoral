"""The platform's MCP server. Agent processes reach ``AgentTools`` through it.

Each agent phase gets a random bearer token bound to one node and one phase;
the token is revoked when the phase ends. ``tools/list`` shows only the tools
that phase allows, and ``tools/call`` checks again. The lead (``lead.py``)
registers its own tool set the same way, one token per reply.

It implements the Streamable HTTP transport in its simplest form: JSON-RPC
over POST on ``/mcp``, one JSON response per request, and no server-initiated
stream (GET returns 405). The client's protocol version is echoed back; the
server uses only initialize, ping, tools/list and tools/call.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import logging
import secrets
import socket
from dataclasses import dataclass, field
from typing import Any, Callable

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import __version__
from .agents import AgentTools, ToolError
from .statemachine import tools_for

log = logging.getLogger("autoresearch.tools")

SERVER_NAME = "autoresearch"
LATEST_PROTOCOL = "2025-06-18"

_NUM01 = {"type": "number", "minimum": 0, "maximum": 1}
_LEVER = {"type": "string", "description": "The one setting, component or method this changes, in 1-4 words "
                                          "(e.g. 'learning rate', 'ridge strength', 'optimizer', 'data augmentation'). "
                                          "Ideas on the same lever share a record: each one tested without a win "
                                          "lowers the priority of the rest, and only 2 may wait at a time."}
_BUILDS_ON = {"type": "array", "items": {"type": "string"},
              "description": "Labels of this project's findings the idea extends or depends on (e.g. ['F1']), or [] "
                             "if it builds on none. Be honest: ideas that build on no finding count as far ideas, "
                             "and the platform keeps some agents on them."}
_DIRECTION = {"type": "string", "description": "The label of the research-map direction this belongs to (e.g. 'D2'). "
                                              "Required when the project has a map; the ledger lists the open "
                                              "directions. Results per test decide how many agents each direction "
                                              "gets, so file ideas under the direction they really test."}
_TYPE = {"type": "string", "enum": ["improvement", "explanation"],
         "description": "improvement: merging it changes the baseline code. explanation: a claim about why or whether something matters; recorded in the ledger only."}


@dataclass(frozen=True)
class ToolSpec:
    description: str
    properties: dict[str, Any]
    required: tuple[str, ...]
    call: Callable[[AgentTools, dict], Any]

    def schema(self) -> dict:
        return {"type": "object", "properties": self.properties, "required": list(self.required),
                "additionalProperties": False}


SPECS: dict[str, ToolSpec] = {
    "ledger": ToolSpec(
        "Everything the project knows so far: hypotheses with their status and verdicts, established findings, "
        "and literature claims. Validation results only.",
        {}, (), lambda t, a: t.ledger(),
    ),
    "record_claim": ToolSpec(
        "Record one atomic claim from the literature in the ledger, marked external. Only claims you can cite.",
        {"claim": {"type": "string"}, "setting": {"type": "string"}, "method": {"type": "string"},
         "effect": {"type": "string"}, "citation": {"type": "string"}},
        ("claim", "citation"), lambda t, a: t.record_claim(**a),
    ),
    "propose_hypothesis": ToolSpec(
        "Add one testable hypothesis to the queue. It must be a claim the platform can check: a single change that "
        "beats the baseline on a target metric, or a claim checked by comparing a measure against a control "
        "condition, or by a computation that passes or fails. To try several values of one setting, "
        "propose ONE hypothesis that sweeps them (\"tuning X over these values improves ...\"), not one per value. "
        "A tournament of pairwise judgments decides which waiting hypotheses run first, on correctness, value, "
        "novelty and feasibility; your estimates only break ties.",
        {"claim": {"type": "string", "description": "One sentence: the change, and that it improves the metric by at "
                                                    "least the minimum effect. Phrase it this way even if you expect no "
                                                    "effect; the verdict tests exactly this claim. Don't name a baseline "
                                                    "version: it runs against main as it is when staffed."},
         "type": _TYPE, "relevance": _NUM01 | {"description": "How much the answer matters to the question."},
         "decisiveness": _NUM01 | {"description": "How cleanly one experiment would settle it."},
         "est_cost": {"type": "number", "minimum": 0, "description": "Estimated compute in GPU-hours (CPU-hours locally)."},
         "lever": _LEVER, "direction": _DIRECTION, "builds_on": _BUILDS_ON},
        ("claim", "type", "relevance", "decisiveness", "est_cost", "lever", "builds_on"),
        lambda t, a: t.propose_hypothesis(**a),
    ),
    "propose_direction": ToolSpec(
        "Open a direction on the research map: a broad line of attack under the root question, such as "
        "'optimization', 'model class', 'input features', 'data', or for open-ended work 'where the effect breaks "
        "down' or 'what drives it'. Directions decide only where agents look; each direction's results (findings "
        "and confirmed surprises per test) decide how many agents it gets.",
        {"name": {"type": "string", "description": "2-6 words."},
         "description": {"type": "string", "description": "One or two sentences: what belongs in this direction and "
                                                          "why it might pay off."}},
        ("name", "description"), lambda t, a: t.propose_direction(**a),
    ),
    "retire_direction": ToolSpec(
        "Retire a direction that no longer makes sense (for example, a merge removed the code it was about). Its "
        "waiting ideas are set aside, not deleted. Don't retire a direction just because it is quiet: the "
        "scheduler already stops staffing quiet directions.",
        {"direction": {"type": "string", "description": "The direction's label, e.g. 'D3'."},
         "reason": {"type": "string"}},
        ("direction", "reason"), lambda t, a: t.retire_direction(**a),
    ),
    "retire_idea": ToolSpec(
        "Set aside one waiting hypothesis that no longer applies to the current main (for example, it tunes code a "
        "merge replaced). It stays visible, marked as set aside.",
        {"hypothesis": {"type": "string", "description": "The hypothesis label, e.g. 'H12'."},
         "reason": {"type": "string"}},
        ("hypothesis", "reason"), lambda t, a: t.retire_idea(**a),
    ),
    "report_surprise": ToolSpec(
        "Report something unexpected in the results. It becomes a new queued hypothesis, never a finding.",
        {"observation": {"type": "string"},
         "claim": {"type": "string", "description": "A testable claim phrased like propose_hypothesis: the change "
                                                    "improves the metric by at least the minimum effect, with no "
                                                    "baseline version named."},
         "type": _TYPE,
         "relevance": _NUM01, "decisiveness": _NUM01, "est_cost": {"type": "number", "minimum": 0},
         "lever": _LEVER, "direction": _DIRECTION | {"description": "Optional: defaults to this hypothesis's direction."}},
        ("observation", "claim", "type", "lever"), lambda t, a: t.report_surprise(**a),
    ),
    "propose_question": ToolSpec(
        "Open a follow-up research question (at most 2 per node). Another agent will propose hypotheses for it "
        "once the queue runs low.",
        {"question": {"type": "string"}, "relevance": _NUM01, "decisiveness": _NUM01},
        ("question",), lambda t, a: t.propose_question(**a),
    ),
    "lock_preregistration": ToolSpec(
        "Lock the pre-registration as the first commit on this hypothesis's branch. Call it before changing "
        "any code. min_effect may be stricter than the project contract, never looser. Choose the evidence the "
        "work needs: deterministic code runs once; for statistical evidence you set seeds. It can only be called once. If the result lands inside your expected "
        "ranges, the platform writes the analysis and you won't be called again for this hypothesis.",
        {"claim": {"type": "string"}, "type": _TYPE,
         "metric": {"type": "string", "description": "For an improvement check: one of the contract's metric names."},
         "min_effect": {"type": "number", "minimum": 0},
         "evidence": {"type": "string", "enum": ["deterministic", "statistical"],
                      "description": "deterministic: the code gives the same output on every run (an exact computation, "
                                     "a construction or witness, a checker, a fixed search), so one run is the evidence "
                                     "and the criterion is checked on its output. statistical: the output varies between "
                                     "runs (training, sampling, noisy timing), so the platform runs a sequential test "
                                     "with up to `seeds` runs per arm and stops early once the answer is clear. Never "
                                     "call varying code deterministic: one lucky run is not evidence."},
         "seeds": {"type": "integer", "minimum": 1,
                   "description": "Statistical evidence only: the most runs per arm you'd need to detect the minimum "
                                  "effect, given how noisy the measure is (2 or more; the contract caps it). Leave it "
                                  "out for deterministic evidence."},
         "est_cost": {"type": "number", "minimum": 0},
         "prediction": {"type": "string", "description": "What you expect to observe, in words, before seeing anything."},
         "expected": {"type": "object", "description": "For EVERY contract metric, the change you expect "
                                                       "(changed minus baseline, in the metric's units) as [low, high]. "
                                                       "Negative means the metric goes down. Give honest ranges: too "
                                                       "narrow and every result surprises you; too wide and none does.",
                      "additionalProperties": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}},
         "check": {"type": "object", "description": "How the claim is checked. Omit it for an improvement check (the "
                                                    "change beats main on a target metric). Otherwise:\n"
                                                    "- comparison: {\"kind\": \"comparison\", \"measure\": name the code "
                                                    "reports, \"better\": \"higher\"|\"lower\" (your predicted direction "
                                                    "for treatment vs control), \"config\": a JSON config file, "
                                                    "\"treatment\": {key: value}, \"control\": {key: value}}. The platform "
                                                    "writes each condition into the config, runs both on the same seeds, "
                                                    "and applies a paired test. Requires min_effect > 0. A good control "
                                                    "is what chance would give (shuffled pairs, random features).\n"
                                                    "- computation: {\"kind\": \"computation\", \"measure\": name the "
                                                    "code reports as 1 (pass) or 0 (fail), \"config\": a JSON config "
                                                    "file, optionally \"condition\": {key: value}, and \"must_fail\": "
                                                    "{key: value}, settings under which the check must fail (a known-false "
                                                    "input, a broken bound, a planted counterexample)}. Supported only if "
                                                    "every run passes and every must_fail run fails, so a check that can't "
                                                    "fail proves nothing. must_fail is required with statistical "
                                                    "evidence and optional with deterministic evidence.\n"
                                                    "Give each hypothesis its own config file and module (e.g. "
                                                    "experiments/H12.json with \"module\": \"experiments.H12\"); the "
                                                    "platform runs exactly the config the check names.\n"
                                                    "For a check, expected is {measure: [low, high]} for the "
                                                    "treatment-minus-control difference, or {\"pass_rate\": [low, high]}.\n"
                                                    "- proof: {\"kind\": \"proof\", \"file\": a .lean file you will "
                                                    "write (e.g. proofs/H12.lean, importing Mathlib), \"theorem\": the "
                                                    "theorem's full Lean name (e.g. H12.main), \"statement\": its "
                                                    "statement as a Lean proposition (what follows the colon), "
                                                    "\"opens\"?: namespaces to open when reading the statement}. Lean "
                                                    "checks it once: supported only if the file compiles with no sorry, "
                                                    "the theorem has exactly that statement, and it uses only the standard "
                                                    "axioms. Evidence is deterministic; leave out seeds and expected. Use "
                                                    "it for claims that are math, not measurements.",
                   "properties": {"kind": {"type": "string", "enum": ["improvement", "comparison", "computation",
                                                                      "proof"]},
                                  "file": {"type": "string"}, "theorem": {"type": "string"},
                                  "statement": {"type": "string"},
                                  "opens": {"type": "array", "items": {"type": "string"}},
                                  "measure": {"type": "string"}, "better": {"type": "string", "enum": ["higher", "lower"]},
                                  "config": {"type": "string"}, "treatment": {"type": "object"},
                                  "control": {"type": "object"}, "condition": {"type": "object"},
                                  "must_fail": {"type": "object"}},
                   "required": ["kind"], "additionalProperties": False},
         "sweep": {"type": "object", "description": "Optional. Test several settings at once: the platform writes "
                                                    "each condition into the JSON config file and runs it, picks the "
                                                    "best on validation, and judges that one alone (with statistical "
                                                    "evidence, a supported best is repeated on fresh data). "
                                                    "Keys must already exist in the file (dots reach nested keys). "
                                                    "With a sweep, committing a code change is optional.",
                   "properties": {"file": {"type": "string", "description": "A JSON config file, e.g. config.json."},
                                  "conditions": {"type": "array", "minItems": 2, "maxItems": 12,
                                                 "items": {"type": "object"},
                                                 "description": "Each condition: {key: value, ...}, e.g. {\"lr\": 0.01}."}},
                   "required": ["file", "conditions"], "additionalProperties": False},
         "invalidates": {"type": "array", "items": {"type": "string"},
                         "description": "Optional: findings (e.g. [\"F6\"]) this test would show to be wrong, for "
                                        "example because their check passed for a trivial reason. If this test "
                                        "becomes a finding, the platform withdraws them."},
         "resources": {"type": "object",
                       "description": "Optional, only when runs go to the cloud: the machine each run of this trial "
                                      "needs, if more than the default, e.g. {\"cpus\": 8, \"memory_gb\": 32, \"gpu\": "
                                      "\"l4\", \"gpus\": 1, \"timeout_min\": 240}. It's written into "
                                      ".autoresearch/project.json with the pre-registration. Ask for no more than the "
                                      "test needs.",
                       "properties": {"cpus": {"type": "integer", "minimum": 1},
                                      "memory_gb": {"type": "number", "minimum": 1},
                                      "gpu": {"type": "string", "enum": ["l4", "a100", "h100"]},
                                      "gpus": {"type": "integer", "minimum": 1},
                                      "timeout_min": {"type": "integer", "minimum": 1}},
                       "additionalProperties": False}},
        ("claim", "evidence", "prediction", "expected"), lambda t, a: t.lock_preregistration(**a),
    ),
    "smoke_test": ToolSpec(
        "Optional. Run the current working tree once on one seed to check that it runs. Reports only whether it ran and, "
        "if it failed, the end of the log. It never reports metrics.",
        {"config": {"type": "string", "description": "Optional: the JSON config to run with, e.g. your check's "
                                                     "config file. Default: the project's own."}},
        (), lambda t, a: t.smoke_test(**a),
    ),
    "lean_check": ToolSpec(
        "Compile Lean 4 with Mathlib on the platform's machine and get Lean's messages back: errors, warnings, "
        "whether it uses sorry. Use it to check math you rely on, or to work on a proof before it's judged. Pass "
        "file (a .lean file in your working tree) or code (Lean source, starting with `import Mathlib`). With theorem "
        "and statement, it also checks that the theorem proves exactly that statement and lists its axioms: the "
        "same test a proof check's verdict uses. Commands that run code (#eval, run_tac, elab, ...) aren't allowed. "
        "A check takes from a few seconds to a few minutes.",
        {"file": {"type": "string", "description": "A .lean file in your working tree, e.g. proofs/H12.lean."},
         "code": {"type": "string", "description": "Lean source to check instead of a file."},
         "theorem": {"type": "string", "description": "Optional: a theorem's full name, e.g. H12.main."},
         "statement": {"type": "string", "description": "Optional: the statement it should prove, as a Lean "
                                                        "proposition."},
         "opens": {"type": "array", "items": {"type": "string"},
                   "description": "Optional: namespaces to open when reading the statement."}},
        (), lambda t, a: t.lean_check(**a),
    ),
    "download": ToolSpec(
        "Download a public file (a published witness, dataset, table, checkpoint or code release) into data/ in "
        "your working tree. The platform fetches it for you, records the URL and SHA-256 in data/SOURCES.json, and "
        "you can then Read it and `commit` it with your code so every run gets the same bytes. Up to 100 MB. Never "
        "retype data by hand from a web page: download the file. For anything larger, have your code fetch it at run "
        "time into os.environ[\"AUTORESEARCH_CACHE\"] (runs have the network).",
        {"url": {"type": "string", "description": "An http(s) URL of the file itself (for example a Zenodo, GitHub "
                                                  "raw, arXiv source or journal supplement link)."},
         "path": {"type": "string", "description": "Optional: where under data/ to save it, e.g. \"ivers/witness.zip\". "
                                                   "Default: the URL's file name."},
         "sha256": {"type": "string", "description": "Optional: the published SHA-256. A file that doesn't match is "
                                                     "discarded. Give it whenever the source publishes one."},
         "unpack": {"type": "boolean", "description": "Optional: unpack a .zip or .tar archive into a folder of the "
                                                      "same name instead of saving the archive."}},
        ("url",), lambda t, a: t.download(**a),
    ),
    "flag_check": ToolSpec(
        "Say the check itself is flawed: the result came from a bug, a trivial or degenerate case, a leak, or a "
        "measure that can't fail, not from what the claim is about. The hypothesis then never replicates or "
        "becomes a finding, whatever its verdict.",
        {"reason": {"type": "string"}}, ("reason",), lambda t, a: t.flag_check(**a),
    ),
    "refine_hypothesis": ToolSpec(
        "Run another trial of this hypothesis on its branch: a sharper or stronger claim, a fixed check, or the "
        "next step of the argument. You design and pre-register it next, on top of the branch's code.",
        {"reason": {"type": "string", "description": "What the next trial changes and why."}}, ("reason",),
        lambda t, a: t.refine_hypothesis(**a),
    ),
    "fork_hypothesis": ToolSpec(
        "Branch a sub-hypothesis off this hypothesis's current code: a lemma, a mechanism, a piece it needs. By "
        "default you work it yourself next; delegate=true hands it to another agent while you continue (you may "
        "fork several that way). Once confirmed on fresh data it merges back into this branch.",
        {"claim": {"type": "string", "description": "The sub-hypothesis, phrased like any hypothesis."},
         "type": {"type": "string", "enum": ["explanation", "improvement"]},
         "delegate": {"type": "boolean"},
         "reason": {"type": "string", "description": "Why this hypothesis needs it."}},
        ("claim",), lambda t, a: t.fork_hypothesis(**a),
    ),
    "conclude_hypothesis": ToolSpec(
        "Conclude with the current trial, which must be supported (and not flagged): the platform confirms it on "
        "fresh data and merges it into main, or into the parent hypothesis for a sub-hypothesis. Say how the claim "
        "stands against prior work, from your own search: novelty is new (nothing reports it, after several "
        "distinct searches), extends (prior work reports something related and this goes further: a new setting, "
        "scale, mechanism or condition), known (prior work already reports substantially the same result) or "
        "contradicts (prior work reports the opposite). Every label but new needs the prior work in sources.",
        {"reason": {"type": "string"},
         "novelty": {"type": "string", "enum": ["new", "extends", "known", "contradicts"]},
         "novelty_note": {"type": "string", "description": "Two to four sentences: what you searched for, the "
                                                           "closest prior work, and how this claim differs from it."},
         "sources": {"type": "array", "items": {"type": "object", "properties": {
             "title": {"type": "string"}, "url": {"type": "string"}}, "required": ["title"],
             "additionalProperties": False}, "description": "Prior work you actually opened, closest first."}},
        (), lambda t, a: t.conclude_hypothesis(**a),
    ),
    "abandon_hypothesis": ToolSpec(
        "Stop working on this hypothesis. Its trials stay in the ledger. In Design, before you lock, this sets it "
        "aside without running anything: use it when prior work already answers the claim (novelty known, with "
        "the sources) or reports the opposite in a way no trial here could overturn (contradicts).",
        {"reason": {"type": "string"},
         "novelty": {"type": "string", "enum": ["new", "extends", "known", "contradicts"]},
         "novelty_note": {"type": "string", "description": "What you searched for and which prior work answers "
                                                           "the claim."},
         "sources": {"type": "array", "items": {"type": "object", "properties": {
             "title": {"type": "string"}, "url": {"type": "string"}}, "required": ["title"],
             "additionalProperties": False}, "description": "Prior work you actually opened, closest first."}},
        ("reason",), lambda t, a: t.abandon_hypothesis(**a),
    ),
    "search_papers": ToolSpec(
        "Search Semantic Scholar for papers: titles, years, venues, citation counts, links and short summaries. "
        "Use it to find prior work and the current best results before you propose, judge or run something, and "
        "open the most relevant ones (WebFetch on the link) before you rely on them.",
        {"query": {"type": "string", "description": "Key terms of the claim or topic."},
         "limit": {"type": "integer", "minimum": 1, "maximum": 25},
         "year": {"type": "string", "description": "Optional year or range, e.g. '2020-' or '2018-2023'."}},
        ("query",), lambda t, a: t.search_papers(**a),
    ),
    "paper_links": ToolSpec(
        "Walk the citation graph one step from a paper: the papers that cite it (citations: newer work, often the "
        "current best) or the papers it cites (references: its foundations).",
        {"paper_id": {"type": "string", "description": "A paper_id from search_papers, or arXiv:<id> / DOI:<doi>."},
         "direction": {"type": "string", "enum": ["citations", "references"]},
         "limit": {"type": "integer", "minimum": 1, "maximum": 50}},
        ("paper_id",), lambda t, a: t.paper_links(**a),
    ),
    "judge_match": ToolSpec(
        "Judge one of this round's matches: which of the two hypotheses should be tested first. Weigh correctness "
        "(well posed, right reasoning, testable by this project's code and standard of evidence), value (how far "
        "either outcome moves the question, given the findings so far), novelty (not already answered by prior "
        "work or the ledger) and feasibility (cost, and whether the effect clears the noise). A tie only when "
        "they are genuinely even. Both ratings update.",
        {"a": {"type": "string", "description": "The first hypothesis's label, as listed."},
         "b": {"type": "string", "description": "The second hypothesis's label."},
         "winner": {"type": "string", "description": "The label of the one to test first, or 'tie'."},
         "rationale": {"type": "string", "description": "Two to five sentences: the deciding reasons, concrete "
                                                       "to these two claims."},
         "flaw_a": {"type": "string", "description": "Only for a fatal flaw in a that no trial could fix (false "
                                                    "premise, untestable here, already answered): it is set "
                                                    "aside, if it didn't win. Leave empty otherwise."},
         "flaw_b": {"type": "string", "description": "The same for b."}},
        ("a", "b", "winner", "rationale"), lambda t, a: t.judge_match(**a),
    ),
    "evolve_hypothesis": ToolSpec(
        "Add a better hypothesis built from the ones you judged: combine two winners, fix a loser's flaw, sharpen "
        "a vague claim, or simplify. It enters the tournament as a newcomer. At most 2 per round; only when it is "
        "clearly stronger than what it comes from.",
        {"claim": {"type": "string", "description": "Phrased like any hypothesis."},
         "parents": {"type": "array", "items": {"type": "string"}, "description": "The labels it evolves from."},
         "type": _TYPE, "lever": _LEVER, "direction": _DIRECTION,
         "relevance": _NUM01, "decisiveness": _NUM01,
         "est_cost": {"type": "number", "minimum": 0},
         "builds_on": _BUILDS_ON | {"description": "Findings it builds on; leave out to inherit its parents'."}},
        ("claim", "parents", "type", "lever"), lambda t, a: t.evolve_hypothesis(**a),
    ),
    "write_meta_review": ToolSpec(
        "Replace the project's meta-review: what kinds of hypotheses keep winning and losing, and why (recurring "
        "flaws, what the findings say is worth testing). Agents proposing new hypotheses read it.",
        {"text": {"type": "string", "description": "At most ten short bullets."}}, ("text",),
        lambda t, a: t.write_meta_review(**a),
    ),
    "commit": ToolSpec(
        "Commit every change in the working directory. Only committed code runs. Files under .autoresearch/ "
        "cannot be changed.",
        {"message": {"type": "string"}}, ("message",), lambda t, a: t.commit(**a),
    ),
    "get_results": ToolSpec(
        "This hypothesis's validation results: per-seed metric values for the change and the baseline, the "
        "verdict the platform computed, how each metric compared with your expected range, and for a sweep "
        "every setting's result.",
        {}, (), lambda t, a: t.get_results(),
    ),
    "write_analysis": ToolSpec(
        "Save your analysis of the results: what happened, whether it matched the prediction, and caveats.",
        {"text": {"type": "string"}}, ("text",), lambda t, a: t.write_analysis(**a),
    ),
}


def mcp_tools_for(phase: str) -> list[str]:
    """Tool names an agent in ``phase`` sees over MCP, in a stable order."""
    allowed = tools_for(phase)
    return [name for name in SPECS if name in allowed]


@dataclass
class _Session:
    tools: Any
    specs: dict[str, ToolSpec]
    names: Callable[[], list[str]]  # the tools this session may use right now
    where: Callable[[], str]  # for "not available in ..." errors
    calls: list[tuple[str, bool]] = field(default_factory=list)


class _QuietServer(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):  # the engine owns signal handling, not this embedded server
        yield


class ToolServer:
    def __init__(self, host: str = "127.0.0.1"):
        self.host = host
        self.port: int | None = None
        self._sessions: dict[str, _Session] = {}
        self._server: _QuietServer | None = None
        self._task: asyncio.Task | None = None
        self.app = Starlette(routes=[Route("/mcp", self._endpoint, methods=["GET", "POST", "DELETE"])])

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/mcp"

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.running:
            return
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind((self.host, 0))
        self.port = sock.getsockname()[1]
        config = uvicorn.Config(self.app, log_level="warning", lifespan="off", access_log=False)
        self._server = _QuietServer(config)
        self._task = asyncio.create_task(self._server.serve(sockets=[sock]))
        while not self._server.started:
            if self._task.done():
                self._task.result()  # surface the startup error
            await asyncio.sleep(0.01)

    async def stop(self) -> None:
        if self._server is not None and self._task is not None:
            self._server.should_exit = True
            await self._task
        self._server = self._task = None
        self._sessions.clear()

    def register(self, tools: AgentTools) -> str:
        return self.register_toolbox(tools, SPECS, lambda: mcp_tools_for(tools.phase),
                                     lambda: f"the {tools.phase} phase")

    def register_toolbox(self, tools: Any, specs: dict[str, ToolSpec], names: Callable[[], list[str]],
                         where: Callable[[], str]) -> str:
        token = secrets.token_urlsafe(32)
        self._sessions[token] = _Session(tools, specs, names, where)
        return token

    def revoke(self, token: str) -> list[tuple[str, bool]]:
        session = self._sessions.pop(token, None)
        return session.calls if session else []

    # -- HTTP -----------------------------------------------------------------

    async def _endpoint(self, request: Request) -> Response:
        auth = request.headers.get("authorization", "")
        session = self._sessions.get(auth.removeprefix("Bearer ").strip()) if auth.startswith("Bearer ") else None
        if session is None:
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        if request.method == "GET":
            return Response(status_code=405)  # no server-initiated stream
        if request.method == "DELETE":
            return Response(status_code=200)
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JSONResponse(_error(None, -32700, "parse error"), status_code=400)
        batch = isinstance(body, list)
        replies = [r for r in [await self._dispatch(session, m) for m in (body if batch else [body])] if r is not None]
        if not replies:
            return Response(status_code=202)
        return JSONResponse(replies if batch else replies[0])

    async def _dispatch(self, session: _Session, msg: Any) -> dict | None:
        if not isinstance(msg, dict) or "method" not in msg:
            return None  # a response from the client; nothing to do
        if "id" not in msg:
            return None  # notification
        mid, method, params = msg["id"], msg["method"], msg.get("params") or {}
        if method == "initialize":
            return _result(mid, {
                "protocolVersion": params.get("protocolVersion") or LATEST_PROTOCOL,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
                "instructions": "Research platform tools. Use only these to act on the project.",
            })
        if method == "ping":
            return _result(mid, {})
        if method == "tools/list":
            return _result(mid, {"tools": [
                {"name": n, "description": session.specs[n].description, "inputSchema": session.specs[n].schema()}
                for n in session.names()
            ]})
        if method == "tools/call":
            return _result(mid, await self._call(session, params.get("name"), params.get("arguments") or {}))
        return _error(mid, -32601, f"method not found: {method}")

    async def _call(self, session: _Session, name: Any, args: Any) -> dict:
        tools = session.tools
        if name not in session.specs or name not in session.names():
            return _tool_error(session, str(name), f"{name} is not available in {session.where()}")
        spec = session.specs[name]
        if not isinstance(args, dict):
            return _tool_error(session, name, "arguments must be an object")
        unknown = set(args) - set(spec.properties)
        missing = [k for k in spec.required if k not in args]
        if unknown or missing:
            problems = ([f"unknown: {', '.join(sorted(unknown))}"] if unknown else []) + \
                       ([f"missing: {', '.join(missing)}"] if missing else [])
            return _tool_error(session, name, "invalid arguments (" + "; ".join(problems) + ")")
        tools.busy = getattr(tools, "busy", 0) + 1
        try:
            value = spec.call(tools, args)
            if inspect.isawaitable(value):
                value = await value
        except ToolError as e:
            return _tool_error(session, name, str(e))
        except (TypeError, ValueError) as e:
            return _tool_error(session, name, f"invalid arguments: {e}")
        except Exception as e:  # the agent gets a message; the engine log gets the traceback
            log.exception("tool %s failed", name)
            return _tool_error(session, name, f"internal error: {e}")
        finally:
            tools.busy -= 1
        session.calls.append((name, True))
        text = value if isinstance(value, str) else json.dumps(value, indent=1, default=str)
        return {"content": [{"type": "text", "text": text if value is not None else "ok"}], "isError": False}


def _tool_error(session: _Session, name: str, message: str) -> dict:
    session.calls.append((name, False))
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _result(mid: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}
