# Autoresearch

A Mac app for recursive research loops, where the scientific method is the agent state and a git graph is the record. Design doc: https://claude.ai/artifact/EVBfXfTpnn3fGGuKfH7NmH

This repository is being built in milestones. **Milestone 1, the engine core, is done**: the full loop runs end to end on a toy ML project, driven by a scripted agent instead of a model.

## Try it

```bash
cd engine && uv sync
uv run autoresearch demo --fresh      # ~7 s; writes ./demo-home
uv run autoresearch status            # graph, findings, progress, git graph
uv run autoresearch doubt F2          # retest a finding on the current main
uv run pytest                         # 46 tests
```

The experiment repo the demo creates is a real git repo: `git -C demo-home/projects/toy-logreg/repo log --graph --all`.

## How it works

- **Nodes are in exactly one phase.** Questions go Survey → Hypothesize. Hypotheses go Design → Run → Analyze → Conclude (`statemachine.py`). What an agent may do depends on the phase: no code changes after seeing results, no results before the pre-registration is locked.
- **Each hypothesis is a branch** `h/H<n>`. Its first commit is the locked pre-registration (`.autoresearch/preregistrations/H<n>.json`). Later commits may not touch `.autoresearch/`, which also holds the evaluation harness, so agent code never sees validation or test data.
- **Verdicts are computed by code** (`verdicts.py`). Supported means the effect is at least the minimum and Welch p < 0.05. Refuted means the 90% CI upper bound is below the minimum effect. Anything else is inconclusive, and the engine adds seeds while budget remains.
- **Everything that touches `main` goes through a merge queue.** A supported result is re-run on fresh seeds on top of the current `main`. Improvements that hold up are merged and become baseline v1, v2, and so on. Explanations are tagged and go into the ledger only. A change that conflicts with `main` is re-queued to be tested again on the new `main`.
- **Doubt** re-measures a finding on the current `main`, with and without it. A failed improvement is reverted, and every improvement merged after it is rechecked.
- **Test is scored only at merges** and is shown to you, never to agents.
- **The budget is one number.** Each staffed node, extra-seed round, replication, and Doubt costs one unit.

## Layout

```
engine/src/autoresearch/
  models.py        enums and records
  contract.py      evaluation contract, metric presets
  verdicts.py      Welch test, CI, verdict rule, guardrails
  statemachine.py  phases, transitions, per-phase tools
  prereg.py        pre-registration validation and hashing
  gitrepo.py       git CLI wrapper (branches, worktrees, scratch merges, reverts)
  jobs.py          job protocol; LocalBackend (subprocesses), FunctionBackend (tests)
  db.py            SQLite store
  scheduler.py     queue order: relevance × decisiveness ÷ cost, manual rank wins
  agents.py        Agent protocol, phase-scoped AgentTools, ScriptedAgent
  engine.py        orchestrator: staffing, phases, merge queue, Doubt, versions
  report.py, cli.py, demo.py
examples/toy_logreg/   numpy logistic regression; harness in .autoresearch/
```

## Next milestones

2. Claude Code agent: `claude -p` per node on your Enterprise login, with `AgentTools` exposed over MCP and the sandbox limited to the node's worktree.
3. Google Cloud: sign-in, a Batch backend with Spot VMs, Cloud Storage for artifacts.
4. The SwiftUI Mac app over a local WebSocket to the engine.
5. Literature survey and novelty check.
