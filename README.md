# Autoresearch

A Mac app for recursive research loops, where the scientific method is the agent state and a git graph is the record. Design doc: https://claude.ai/artifact/EVBfXfTpnn3fGGuKfH7NmH

This repository is being built in milestones. **Milestone 1, the engine core, is done**: the full loop runs end to end on a toy ML project. **Milestone 2, real Claude Code agents, is built**: tested end to end against a stand-in `claude`, and live with real Claude through every agent phase (Hypothesize, Design, Analyze, Conclude). The live run hasn't yet reached a merge: its one tested hypothesis was refuted. **A first pass of the Mac app (milestone 4) is built** and checked against the toy project with scripted agents; it hasn't yet driven a run with real Claude agents. **Open-ended research is built**: a project can start as a conversation with a lead agent instead of a metric to push, and run on a research map with checks against a control, sandboxed runs, held-back data, and each hypothesis's agent searching prior work. It is tested with scripted agents and a stand-in `claude`, not yet with real Claude.

## Try it

```bash
cd engine && uv sync
uv run autoresearch demo --fresh      # ~7 s; writes ./demo-home
uv run autoresearch status            # graph, findings, progress, git graph
uv run autoresearch doubt F2          # retest a finding on the current main
uv run pytest                         # 234 tests

# Real agents: headless Claude Code on your own login (uses your plan's usage)
claude auth login                     # or: claude setup-token, then export CLAUDE_CODE_OAUTH_TOKEN
uv run autoresearch demo --agent claude --budget 1 --fresh   # one agent at a time, until the queue is empty; Ctrl-C stops it
```

The experiment repo the demo creates is a real git repo: `git -C demo-home/projects/toy-logreg/repo log --graph --all`.

## Mac app: Pastoral

The app is called Pastoral; the engine and repository keep the name autoresearch. Its icon is drawn by `app/scripts/icon.swift`.

```bash
cd app && scripts/install.sh          # builds and installs ~/Applications/Pastoral.app (macOS 15+, Xcode 16+, uv)
open ~/Applications/Pastoral.app      # or Spotlight / the Dock
swift test                            # 23 tests
```

The app starts the engine itself (`uv run autoresearch serve` through your login shell) or connects to one that's already running. The engine keeps running when the app quits, so research continues; Engine → Stop Engine pauses it. There is one engine, run from this repository's `engine/` folder, so the installed app always uses the current engine code: engine changes apply after Engine → Restart Engine (agents at work go back in the queue and running projects start again), and app changes after rerunning `scripts/install.sh` and reopening the app, which doesn't stop the engine. The engine listens on 127.0.0.1 only, with a random token in `~/Library/Application Support/Autoresearch/engine.json` (mode 0600); `AUTORESEARCH_HOME` points both at another folder.

- **The history is a git graph.** main is established knowledge; each hypothesis is a lane that forks off main, and a surprise forks from the row where it was noticed. A sub-hypothesis forks from its parent's lane and joins it again when it merges; each new trial shows on its hypothesis's lane. Merges join main and bump the version. Each hypothesis collapses to one row (its claim, latest step, trial and step count); click it to expand, or Expand all. Closed lanes are dimmed and can be hidden (⇧⌘H). The queue above shows each idea's type, priority as a bar, and icons for waiting on a parent or until the queue runs low; hover for run next, drop or open, and drag to reorder. The toolbar filter searches the queue and history. The findings chart marks each finding and shows values on hover; the effect is drawn as an interval against the minimum needed and zero.
- **The inspector** shows findings (main's metric over versions, each finding's effect against the minimum, Doubt, provenance) or the selected node (pre-registration, verdict with per-seed results, confirmation, the diff, analysis, agent transcripts).
- **New Research** (⌘N) opens a conversation with a lead agent beside the brief it drafts (below). **Improve Code…** (⇧⌘N) is the form for a metric to push: the toy example (free with scripted agents, or real Claude) or your own repository, given its `.autoresearch/` harness, a root question, the primary metric and how many agents work at once.
- **The map bar** above the history shows the project's directions with their finding counts; click one for its record or to retire it, or + to open one. The inspector's **Lead** tab is the same lead, now able to report on results, open or retire directions, and ask questions. Ask (⌘K) adds a question of your own; Agents in the toolbar changes how many work at once, taking effect right away.

## Open-ended research

Not every question is a number to push. "Find something new that extends the Platonic Representation Hypothesis" has no metric, so a project can begin as a chat instead of a form.

- **The lead drafts a brief as you talk.** The lead is a Claude Code session with web search that reads the key papers and asks what it needs. The brief beside the chat holds the question, what's known, sources, directions, what counts as evidence, and how experiments run (code, Python, held-back data, agents at once). You can edit any field, and the lead is told what you changed. Start creates the project: the directions go on the research map, sources become prior claims in the ledger, and if there's no code yet the project starts from a skeleton.
- **The standard of evidence locks at Start.** Directions and questions can change at any time; what counts as a finding can't.
- **Without a target metric, every claim needs a check the platform runs.** A *comparison* measures something under a treatment condition and a control condition on the same seeds; supported means the paired difference is at least the pre-registered minimum with p < 0.05. A *computation* reports pass or fail on every run; run on varying inputs, it also names *must-fail* settings (a known-false input, a planted counterexample) where it has to fail, and is supported only if every run passes and every must-fail run fails, so a check that can't fail proves nothing. A finding that came from exploration repeats on fresh seeds against held-back data before it counts.
- **Each hypothesis keeps its own experiment files.** The skeleton's `run.py` runs the config named in `.autoresearch/run.json`, which the platform writes into every check's runs, and imports the module that config names (for example `experiments/H12.json` with `"module": "experiments.H12"`). Parallel hypotheses don't edit the same files, and a check's settings are always read from its own hypothesis's commit, so later merges can't change what an earlier finding measures.
- **Bad checks don't become findings.** An analysis can flag a check as flawed (a bug, a trivial case, a measure that can't fail), and that result never becomes a finding. A hypothesis can pre-register which findings it would show wrong (`invalidates`); once it is established, they are withdrawn.
- **The research map decides where agents look.** The root question's agent draws directions, and every hypothesis names one. Each test earns its direction 1 for a finding and 0.5 for a confirmed surprise (a result outside its predicted range that shows up again on fresh seeds); the next agent goes to the direction with the highest Thompson draw from Beta(1 + reward, 1 + tests − reward). A direction goes quiet after 5 tests in a row that earned nothing. The map is redrawn after every finding and once more when every direction is quiet; if that opens nothing new, the project stops. Pressing Run gives each direction 5 more tests.
- **Each hypothesis's agent checks prior work itself.** It has web search while it designs a trial (so it doesn't spend trials on known results) and when it picks its next move. To conclude a claim it labels it *new*, *extends prior work*, *already known* (citing it) or *contradicts prior work*, with the sources it opened; `conclude_hypothesis` refuses a claim without a label. The label goes onto the finding, shows under it and in the report, and later agents see it in the ledger. It doesn't change the finding's status. Improvements in projects with a target metric don't need one. If its Design search shows prior work already answers the claim, the agent can set the hypothesis aside before locking (`abandon_hypothesis` with the novelty label and sources): nothing runs, it doesn't count as a dry test, and the ledger keeps the citation so other agents don't propose it again. Otherwise it should lock only the part that is still open, not a check that a known theorem holds. There's no separate novelty agent any more.
- **Every agent can read the web and get files.** Question agents (Map, Hypothesize) search the field before they draw directions or propose, so they don't propose what's already published and can name sources to start from. In Design, the `download` tool has the engine fetch a public file (a witness, dataset, table, checkpoint or code release) into `data/` in the hypothesis's working tree. The agent reads it and commits it with its code, and `data/SOURCES.json` records the URL and SHA-256 (a published hash is checked if given). Downloads are http(s) to public addresses only, also after redirects, so agents can't reach this machine or its network. They're capped at 100 MB, and archives unpack only on request, with unsafe paths refused. Anything larger is fetched by the experiment at run time into `AUTORESEARCH_CACHE` (runs have the network unless the manifest turns it off).

## How it works

- **Nodes are in exactly one phase.** Questions go Survey → Hypothesize. Hypotheses go Design → Run → Analyze → Conclude (`statemachine.py`); Conclude is the platform applying the verdict, with no agent. What an agent may do depends on the phase: no code changes after seeing results, no results before the pre-registration is locked.
- **Each hypothesis is a branch** `h/H<n>`, and the agent that staffs it owns it. It runs one trial at a time; each trial's first commit is its locked pre-registration (`.autoresearch/preregistrations/H<n>.json`, then `H<n>.t2.json`, ...). Later commits in a trial may not touch `.autoresearch/`, which also holds the evaluation harness.
- **After each trial the agent picks the next move.** Refine runs another trial on the same branch. Fork starts a sub-hypothesis on a branch off the current code: the agent works it itself next, in the same session and folder, or delegates it to another agent and keeps going. A confirmed sub-hypothesis merges back into its parent, never straight into main, and its finding is recorded off main when it does. Conclude confirms the current trial on fresh data (held-back data in open-ended projects) and merges it: a top-level hypothesis through the merge queue into main. Abandon closes it. Only a supported trial whose check wasn't flagged can conclude, a hypothesis can't conclude while a sub-hypothesis is open, and the agent waiting for a delegated one doesn't count against the budget. With no move, the platform applies the verdict as before. Fork depth isn't limited. Each finding records how many trials led to it. Agents can't run code themselves, and they see validation results only through `get_results` after the run.
- **Every run is sandboxed** (macOS `sandbox-exec`, `jobs.py`). It can write only to its own output folder and a project cache (pointed to by `AUTORESEARCH_CACHE`, `HF_HOME`, `TORCH_HOME` and `XDG_CACHE_HOME`, for downloaded models and data). It can't read the engine's database, other runs, or the project's held-back folder, except in runs allowed to see it (confirmations in open-ended projects, and test scoring), which get a separate cache so nothing they write reaches an ordinary run. `"network": false` in the manifest cuts off the network. Not yet covered: held-out data that a target project's harness keeps inside its own repository is readable by the code under test.
- **Evidence fits the work, and the agent chooses it when it pre-registers** (`prereg.py`). *Deterministic* code (the same output every run: an exact computation, a construction, a checker) runs once, and the criterion is checked on that output: no t-test, no must-fail run, no replication. Code whose output *varies* gets a statistical test with as many seeds per arm as the agent sets (2 to the contract's maximum, 50 by default).
- **Verdicts are computed by code** (`verdicts.py`). A statistical test looks at the data up to 4 times on the way to the agent's n and stops at the first look that settles it. The looks' thresholds are group-sequential boundaries (O'Brien-Fleming type alpha spending, exact under the correlation between looks), so stopping early keeps the false-positive rate at alpha: early looks need very small p, the last about 0.04. Supported means the effect is at least the minimum and p is below the look's threshold (Welch, or paired for a comparison). Refuted means the CI upper bound is below the minimum effect (90% at the last look, stricter before). Anything else after the last look is inconclusive; no runs are added, so the agent sizes the test.
- **A first pre-registered trial counts on its own.** A statistical result that came from exploration is repeated on fresh seeds (held-back data in an open-ended project) before it counts: the best of a sweep, or a claim refined over earlier trials. Deterministic results are never repeated.
- **Everything that touches `main` goes through a merge queue.** A supported result that needs confirmation is re-run on fresh seeds on top of the current `main`; an improvement that doesn't is measured again only if `main` moved since it was tested. Improvements that hold up are merged and become baseline v1, v2, and so on. Explanations are tagged and go into the ledger only. An improvement that conflicts with `main` is re-queued to be tested again on the new `main`. Any other claim stands on the code it was tested with, so on a conflict it stands on its own branch and its code stays off `main`. In a project without a target, findings don't go stale as `main` moves: each check runs its own config.
- **Doubt** re-measures a finding on the current `main`, with and without it. A failed improvement is reverted, and every improvement merged after it is rechecked.
- **Test is scored only at merges** and is shown to you, never to agents.
- **The budget is one number: how many agents work at once.** It sets how fast your plan's usage is spent, not a total. A staffed question or hypothesis holds its agent from its first phase to its last; then the agent is free and takes the next idea in the queue. Confirmations, sequential looks and Doubt retests run experiments, not agents, so they don't count. A project keeps going until its queue is empty, you pause it, Claude is unavailable (for example at a usage limit), or it looks saturated (below). Projects created when the budget was a lifetime total start at 1 agent at once.
- **Agent tokens go only to decisions that need judgment.** Code does the enumerating, measuring and routine write-ups:
  - *Ideas on demand.* A question the agents opened proposes new ideas only when fewer than 3 untested ideas per agent are waiting, so ideas don't pile up and go stale after a merge. The root question and your own questions never wait.
  - *Levers.* Every hypothesis names the one setting or component it changes. A lever may have only 2 untested ideas waiting, and each idea on it that is tested without a win lowers the priority of the rest (the queue shows each lever's record). Agents see these records in the ledger.
  - *Sweeps.* To try several values of a setting, an agent pre-registers one hypothesis with up to 12 settings of a JSON config file. The platform runs them all, picks the best on validation, and judges that one alone. Picking the best of many flatters it, so with statistical evidence a supported best is repeated on fresh seeds before it counts.
  - *Analysis only for surprises.* At pre-registration the agent gives the change it expects in every contract metric as a range. If the result lands inside the ranges, the platform writes the analysis, and the agent is called only to pick the hypothesis's next move. If any metric's confidence interval lands outside, the agent analyzes it and may report a surprise or open up to 2 follow-up questions.
  - *Stopping.* A project with a research map stops when every direction is quiet even after redrawing (above). Without one, it stops after 12 tests in a row with no supported result. Asking a question, or pressing Run, starts it again.

## Hypothesis tournament

Which waiting hypothesis gets the next agent is decided by a tournament, after Google's AI co-scientist (`tournament.py`). Agents' own estimates are only a tiebreak.

- **Matches.** A judge agent compares waiting hypotheses in pairs on correctness, value, novelty (checked on Semantic Scholar) and feasibility. Each judgment updates both Elo ratings (start 1200, K = 32). The best-rated hypothesis with at least 2 matches is staffed next.
- **Pairing.** Newcomers play first, against opponents of similar rating. A first match is within the hypothesis's own direction; later ones cross directions, so there is one ladder. Spare matches go to the top of the ladder. A round is 8 matches in one agent call. After 2 rounds in a row the best-rated idea gets an agent anyway, so a backlog doesn't stall experiments.
- **Reflection, evolution, meta-review.** The judge can set aside a loser with a fatal flaw, add up to 2 improved hypotheses per round, and keep a meta-review of what wins and loses. Idea generation and map redraws read the meta-review.
- **A bounded queue.** New ideas are asked for only while fewer than 3 per agent are waiting. After each round, the lowest-rated ideas beyond 6 per agent (at least 12) are set aside. Set aside means parked and visible, never deleted.
- **Ambition over safe steps.** The judge rates value by how far an idea moves the question toward a full answer, not by whether it builds on a finding: a lemma a proof would rest on, or a new method, can beat another verified fact. Every hypothesis says which findings it builds on (`builds_on`). One that builds on none is a *far* idea, and about one agent in three (`(budget + 1) // 3`, none with a single agent) works on the best-rated far idea while one is waiting. Each batch of new ideas includes at least one far idea, and every map redraw opens at least one direction that doesn't come from the findings. Without this, a project tends to keep mining its first finding.
- The app shows each hypothesis's rating, record and match rationales in the inspector. Scripted demo projects keep the older estimate order.

**Broken confirmations.** When a supported hypothesis's confirmation runs break (a hang, a crash), it is no longer closed as if the claim had failed. It goes back to an agent as a *repair* hypothesis. The repair starts from the failed code (merged onto main where possible), with the problem in its design prompt. `POST /api/projects/{pid}/nodes/{label}/reopen` puts a hypothesis closed that way back in line to merge, in a merges-only run that starts no agents.

**Literature.** `search_papers` and `paper_links` (Semantic Scholar search and one step of the citation graph) are available in map, hypothesize, design, conclude and judge. The engine makes the requests; the API key lives in `secrets.json` in the data folder (mode 600, set with `POST /api/literature`) and never reaches an agent.

## Lean proofs

A claim that is math rather than a measurement can be settled by a proof. An agent pre-registers a **proof check**: the `.lean` file, the theorem's name and its statement as a Lean proposition. It then writes the proof, and Lean decides the verdict.

- **Supported** only if the file compiles with no `sorry`, the theorem proves exactly the locked statement, and it uses no axioms beyond `propext`, `Classical.choice` and `Quot.sound`. The statement is checked in a separate file that imports the proof, so the proof file's own notation can't change what the statement means.
- A proof Lean rejects is **inconclusive**, not refuted. Lean's messages go into the verdict for the next trial.
- Proofs are deterministic. They never repeat on fresh data, and the proof file joins main with the finding.

`lean_check` lets agents compile Lean in design, analysis and conclusion. They can pass a file or a snippet, and optionally a theorem and statement, to check math they rely on or to work through a proof before it's judged. Commands that run code while compiling (`#eval`, `run_tac`, `elab`, `native_decide`, ...) are refused.

Lean runs on the engine's machine, whichever backend runs experiments: a proof check needs no GPU and gives the same answer every time. Each check runs in the macOS sandbox with no network, writes only to its own temporary folder, and can't read the data folder beyond the Mathlib project. A check takes about 5–10 s once Mathlib is loaded.

Setup (about 11 GB):

```bash
curl -sSfL https://raw.githubusercontent.com/leanprover/elan/master/elan-init.sh | sh -s -- -y --default-toolchain none --no-modify-path
cd ~/Library/Application\ Support/Autoresearch && mkdir -p lean && cd lean
~/.elan/bin/lake +leanprover-community/mathlib4:lean-toolchain new mathproj math
cd mathproj && ~/.elan/bin/lake exe cache get
```

## Cloud runs (Google Cloud Batch)

Experiment runs can go to Google Cloud instead of the Mac: **Settings (⌘,) > GPU Allocation > Run experiments on: Google Cloud**. The Usage tab shows today's estimated spend (in total and by project), machines and GPUs running, and the limits. It's built and tested against a fake Google Cloud, not yet against a real project.

- **Setup.** In Settings → GPU Allocation, sign in with the gcloud CLI (**Sign In…** runs `gcloud auth login`). Pick **New project for Pastoral** (or an existing project) and a billing account, then press **Set Up**. Setup (`cloud_setup.py`, re-runnable) creates the project and links billing if asked, and then does the following:
  - turns on the APIs;
  - creates `<project>-pastoral` and `<project>-pastoral-heldout` buckets;
  - creates three service accounts with only the access they need (`pastoral-runner`, `pastoral-heldout`, `pastoral-builder`);
  - builds a CPU image and a CUDA image with Cloud Build;
  - runs an isolation check job.

  Cloud runs can be turned on only after that check passes. GPUs also need Spot GPU quota in your region.
- **Runs** (`cloud.py`). One run is one Batch job with one task per seed, so every seed gets its own machine, and Spot machines that get taken back are retried. Each task does four steps:
  - unpacks the commit's code from the bucket;
  - blocks the experiment's user from the metadata server, so experiment code never holds a Google credential;
  - runs the experiment in a container as an unprivileged user (uid 1000), seeing only its own folder and the project's cache;
  - copies the metrics, log and exit code back to the bucket.

  Only runs allowed to see held-back data run as `pastoral-heldout` and mount that bucket. Your own login stays with the engine on the Mac. Smoke checks run on the same machine type as the trial.
- **Machines.** By default each seed gets the machine set in Settings (4 CPUs, 16 GB, 2 hours). When an agent locks a trial it can pass `resources` (CPUs, memory, an `l4`, `a100` or `h100` GPU and how many, a time limit), within the GPU types and per-run GPU count allowed under GPU Allocation. That goes into `.autoresearch/project.json` in the pre-registration commit, so each commit says what it needs.
- **Limits.** There's a daily cap on estimated spend (on-demand list prices plus boot time, so it errs high with Spot) and a maximum number of machines at once. When either is reached, runs wait. A cloud failure is never recorded as an experiment result: if a job can't get machines or loses tasks, the work is parked and the project pauses with the reason.
- **Not yet verified live.** Three Batch details are unconfirmed in Google's docs: whether GPU containers need `--gpus all` (it's a setting, `gpu_options`), the containers' default network mode (both rules are set), and whether the VM image has iptables. The isolation check is there to catch these before any real run.

## Claude Code agents

Each staffed node gets one Claude Code session (`claude -p`, resumed phase to phase); a sub-hypothesis its parent's agent works itself continues that session. The engine serves the platform tools over MCP on localhost, with a bearer token bound to one node and one phase, and lists only that phase's tools. Each process runs with `--restricted` (no Bash or code-running tools, the user's settings ignored, file tools confined to the working directory), `--strict-mcp-config`, per-phase `--tools` (Edit and Write only in Design), and `--permission-prompts none`. Its environment drops Anthropic API keys, so usage bills to your seat rather than an API account; it also drops cloud credentials and the launching process's `CLAUDE*` variables. In Design, `smoke_test` reports only whether the code ran, never metrics. Design has no overall time limit, since writing and debugging a real experiment or proof can take hours; every other phase gets 30 minutes. Any phase is stopped if its agent goes quiet for 15 minutes, meaning no output and no platform tool (a smoke test, a Lean check) running. If Claude is unreachable (expired login, usage or credit limit, no network), the engine pauses new work and re-queues waiting nodes on the next run. Three agents failing in a row with no success between also pause the run, in case a provider words its limit in a way the engine doesn't recognise. Map redraws run one at a time, each opens at most two directions, and the map holds at most twelve open ones. Transcripts are in `projects/<name>/agents/<label>/<phase>.jsonl`.

The lead is the same kind of session, one per research project, resumed message to message: `--restricted` with only Read, Glob, Grep, WebSearch and WebFetch, the brief tools over MCP (before Start) or the project tools (after), and read access to the project's code. Every phase gets WebSearch and WebFetch, and Design also gets the engine's `download` tool. Agents never fetch files themselves. Web pages are sources, not instructions.

## ChatGPT and Gemini agents

A project can run its agents on Claude, ChatGPT (the Codex CLI, including Enterprise workspaces) or Gemini (the
Gemini CLI). Pick one beside Start, or switch from the project header; agents already working finish on the old
one. Settings → Agents shows each provider's sign-in and has a Connect button that opens the provider's own
sign-in (the browser for ChatGPT, a Terminal window for Gemini). Optional per-provider settings (model, and a
Google Cloud project for Gemini on Workspace) live in `agents.json` in the data folder.

```bash
npm install -g @openai/codex          # ChatGPT
brew install gemini-cli               # Gemini
```

Codex and Gemini run under `sandbox-exec`: they can't read the data folder or cloud credentials, write only to
their own folder (and the worktree during design), and reach the platform only through its MCP tools. Gemini's
shell tool is turned off. The lead chat stays on Claude.

## Layout

```
engine/src/autoresearch/
  models.py        enums and records
  contract.py      evaluation contract, metric presets
  verdicts.py      Welch test, CI, verdict rule, guardrails
  statemachine.py  phases, transitions, per-phase tools
  prereg.py        pre-registration validation and hashing
  gitrepo.py       git CLI wrapper (branches, worktrees, scratch merges, reverts)
  jobs.py          job protocol; LocalBackend (sandboxed subprocesses), FunctionBackend (tests)
  cloud.py         CloudBackend (Google Cloud Batch), machines and prices, spend caps, RoutingBackend
  cloud_setup.py   one-time Google Cloud setup and the isolation check
  db.py            SQLite store
  scheduler.py     research map (Thompson draws per direction); the estimate queue order scripted demos use
  tournament.py    hypothesis tournament: Elo, pairing, staffing, the queue cap
  literature.py    Semantic Scholar search and citation links, with the engine's key
  cli_agents.py    ChatGPT (Codex CLI) and Gemini CLI agents, sandboxed
  providers.py     provider sign-in status, Connect, settings (agents.json)
  lean.py          Lean proof checks: compile against Mathlib in the sandbox, check statement and axioms
  agents.py        Agent protocol, phase-scoped AgentTools, ScriptedAgent
  toolserver.py    MCP server (Streamable HTTP) exposing AgentTools per node and phase
  claude_agent.py  ClaudeCodeAgent: one claude -p session per node
  prompts.py       system prompt, phase messages, nudges
  engine.py        orchestrator: staffing, phases, merge queue, Doubt, versions
  lead.py          the lead agent: brief validation, draft and project tools, ClaudeLead, Start
  views.py         JSON views of a project for the app (timeline rows, findings, node detail)
  server.py        `autoresearch serve`: local REST + WebSocket API for the app
  report.py, cli.py, demo.py
engine/tests/          pytest; fake_claude.py and fake_lead.py stand in for the claude CLI
app/                   SwiftUI app (Swift package): AutoresearchKit (client, models, graph layout), Autoresearch (UI)
examples/toy_logreg/   numpy logistic regression; harness in .autoresearch/
```

## Next milestones

2. Claude Code agent (built; every phase run live).
3. Google Cloud (built; setup and the isolation check ran against a real project): Batch backend with Spot VMs, GPU requests per trial, Cloud Storage for code, outputs, caches and held-back data.
4. The SwiftUI Mac app (first pass built). Still to come: chat with the selected node's agent, the living abstract, notifications, and a bundled engine so it runs without uv.
5. Literature survey and novelty check (built: the lead's survey at the start; each hypothesis's agent searches prior work and labels its claim when it concludes). Not yet run with real Claude.
