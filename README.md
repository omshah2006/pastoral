# Autoresearch

A Mac app for recursive research loops, where the scientific method is the agent state and a git graph is the record. Design doc: https://claude.ai/artifact/EVBfXfTpnn3fGGuKfH7NmH

This repository is being built in milestones. **Milestone 1, the engine core, is done**: the full loop runs end to end on a toy ML project. **Milestone 2, real Claude Code agents, is built**: tested end to end against a stand-in `claude`, and live with real Claude through every agent phase (Hypothesize, Design, Analyze, Conclude). The live run hasn't yet reached a merge: its one tested hypothesis was refuted. **A first pass of the Mac app (milestone 4) is built** and checked against the toy project with scripted agents; it hasn't yet driven a run with real Claude agents.

## Try it

```bash
cd engine && uv sync
uv run autoresearch demo --fresh      # ~7 s; writes ./demo-home
uv run autoresearch status            # graph, findings, progress, git graph
uv run autoresearch doubt F2          # retest a finding on the current main
uv run pytest                         # 72 tests

# Real agents: headless Claude Code on your own login (uses your plan's usage)
claude auth login                     # or: claude setup-token, then export CLAUDE_CODE_OAUTH_TOKEN
uv run autoresearch demo --agent claude --budget 1 --fresh   # one agent at a time, until the queue is empty; Ctrl-C stops it
```

The experiment repo the demo creates is a real git repo: `git -C demo-home/projects/toy-logreg/repo log --graph --all`.

## Mac app

```bash
cd app && scripts/bundle.sh           # builds app/build/Autoresearch.app (macOS 15+, Xcode 16+, uv)
open build/Autoresearch.app
swift test                            # 9 tests
```

The app starts the engine itself (`uv run autoresearch serve` through your login shell) or connects to one that's already running. The engine keeps running when the app quits, so research continues; Engine → Stop Engine pauses it. The engine listens on 127.0.0.1 only, with a random token in `~/Library/Application Support/Autoresearch/engine.json` (mode 0600); `AUTORESEARCH_HOME` points both at another folder.

- **The history is a git graph.** main is established knowledge; each hypothesis is a lane that forks off main, and a surprise forks from the row where it was noticed. Merges join main and bump the version. Closed lanes are dimmed and can be hidden (⇧⌘H). Queued ideas wait above as dashed stubs; right-click one to run it next.
- **The inspector** shows findings (main's metric over versions, each finding's effect against the minimum, Doubt, provenance) or the selected node (pre-registration, verdict with per-seed results, replication, the diff, analysis, agent transcripts).
- **New Project** (⌘N) runs the toy example (free with scripted agents, or real Claude) or your own repository, given its `.autoresearch/` harness, a root question, the primary metric and how many agents work at once. Ask (⌘K) adds a question of your own; Agents in the toolbar changes how many work at once, taking effect right away.

## How it works

- **Nodes are in exactly one phase.** Questions go Survey → Hypothesize. Hypotheses go Design → Run → Analyze → Conclude (`statemachine.py`); Conclude is the platform applying the verdict, with no agent. What an agent may do depends on the phase: no code changes after seeing results, no results before the pre-registration is locked.
- **Each hypothesis is a branch** `h/H<n>`. Its first commit is the locked pre-registration (`.autoresearch/preregistrations/H<n>.json`). Later commits may not touch `.autoresearch/`, which also holds the evaluation harness. Agents can't run code themselves, and they see validation results only through `get_results` after the run. Not yet enforced: the code an agent commits runs inside the harness process, so it could read the held-out data instead of only the training split it is handed.
- **Verdicts are computed by code** (`verdicts.py`). Supported means the effect is at least the minimum and Welch p < 0.05. Refuted means the 90% CI upper bound is below the minimum effect. Anything else is inconclusive, and the engine adds seed rounds up to the contract's maximum.
- **Everything that touches `main` goes through a merge queue.** A supported result is re-run on fresh seeds on top of the current `main`. Improvements that hold up are merged and become baseline v1, v2, and so on. Explanations are tagged and go into the ledger only. A change that conflicts with `main` is re-queued to be tested again on the new `main`.
- **Doubt** re-measures a finding on the current `main`, with and without it. A failed improvement is reverted, and every improvement merged after it is rechecked.
- **Test is scored only at merges** and is shown to you, never to agents.
- **The budget is one number: how many agents work at once.** It sets how fast your plan's usage is spent, not a total. A staffed question or hypothesis holds its agent from its first phase to its last; then the agent is free and takes the next idea in the queue. Replications, extra seed rounds and Doubt retests run experiments, not agents, so they don't count. A project keeps going until its queue is empty, you pause it, Claude is unavailable (for example at a usage limit), or it looks saturated (below). Projects created when the budget was a lifetime total start at 1 agent at once.
- **Agent tokens go only to decisions that need judgment.** Code does the enumerating, measuring and routine write-ups:
  - *Ideas on demand.* A question the agents opened proposes new ideas only when fewer than 3 untested ideas per agent are waiting, so ideas don't pile up and go stale after a merge. The root question and your own questions never wait.
  - *Levers.* Every hypothesis names the one setting or component it changes. A lever may have only 2 untested ideas waiting, and each idea on it that is tested without a win lowers the priority of the rest (the queue shows each lever's record). Agents see these records in the ledger.
  - *Sweeps.* To try several values of a setting, an agent pre-registers one hypothesis with up to 12 settings of a JSON config file. The platform runs them all on the discovery seeds, picks the best on validation, and judges and replicates that one alone. Picking the best of many flatters it; replication on fresh seeds keeps that honest.
  - *Analysis only for surprises.* At pre-registration the agent gives the change it expects in every contract metric as a range. If the result lands inside the ranges, the platform writes the analysis and no agent is called again. If any metric's confidence interval lands outside, the agent analyzes it and may report a surprise or open up to 2 follow-up questions.
  - *Saturation stop.* After 12 tests in a row with no supported result, no new agents start. Asking a question, or pressing Run, allows another 12.

## Claude Code agents

Each graph node gets one Claude Code session (`claude -p`, resumed phase to phase). The engine serves the platform tools over MCP on localhost, with a bearer token bound to one node and one phase, and lists only that phase's tools. Each process runs with `--restricted` (no Bash or code-running tools, the user's settings ignored, file tools confined to the working directory), `--strict-mcp-config`, per-phase `--tools` (Edit and Write only in Design), and `--permission-prompts none`. Its environment drops Anthropic API keys, so usage bills to your seat rather than an API account; it also drops cloud credentials and the launching process's `CLAUDE*` variables. In Design, `smoke_test` reports only whether the code ran, never metrics. If Claude is unreachable (expired login, usage limit, outage), the engine pauses new work and re-queues waiting nodes on the next run. Transcripts are in `projects/<name>/agents/<label>/<phase>.jsonl`.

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
  scheduler.py     queue order: relevance × decisiveness ÷ cost × lever payoff, manual rank wins; ideas on demand
  agents.py        Agent protocol, phase-scoped AgentTools, ScriptedAgent
  toolserver.py    MCP server (Streamable HTTP) exposing AgentTools per node and phase
  claude_agent.py  ClaudeCodeAgent: one claude -p session per node
  prompts.py       system prompt, phase messages, nudges
  engine.py        orchestrator: staffing, phases, merge queue, Doubt, versions
  views.py         JSON views of a project for the app (timeline rows, findings, node detail)
  server.py        `autoresearch serve`: local REST + WebSocket API for the app
  report.py, cli.py, demo.py
engine/tests/          pytest; fake_claude.py stands in for the claude CLI
app/                   SwiftUI app (Swift package): AutoresearchKit (client, models, graph layout), Autoresearch (UI)
examples/toy_logreg/   numpy logistic regression; harness in .autoresearch/
```

## Next milestones

2. Claude Code agent (built; every phase run live).
3. Google Cloud: sign-in, a Batch backend with Spot VMs, Cloud Storage for artifacts.
4. The SwiftUI Mac app (first pass built). Still to come: chat with the selected node's agent, the living abstract, drag to reorder the queue, notifications, and a bundled engine so it runs without uv.
5. Literature survey and novelty check.
