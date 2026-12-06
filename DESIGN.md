# Software Factory — Design

Goal: deterministic, token-efficient pipeline from requirements to shipped code.
Diagrams: [ARCHITECTURE.md](ARCHITECTURE.md) — update it with any change here.

## Stages
0. Architecture — create/maintain the `context/` snapshot (manual, from its own page)
1. Spec — one requirement document → BDD + glossary + NFRs → tickets (manual: Create tickets)
2. Plan — per ticket: design → functional tests → steps → context pack → doc updates
3. Build — light model follows the plan
4. Verify / Escalate — run tests, classify failures, route back
5. Close — apply doc updates, flip ADR status, mark ticket done

## Tasks per agent
**0. Architecture**
1. Turn an existing codebase into the snapshot (`context/`, decisions as rules + ADR records)
2. Create snapshot for a new project from requirements/NFRs/chosen stack
3. Scan code and fix gaps/drift in the snapshot

**1. Spec**
1. Requirements → BDD scenarios
2. Build/maintain glossary
3. Extract NFRs that can't be scenarios → `nfr.md`
4. Log ambiguities → `questions.md` (never guess); any open question stops spec until answered in the inbox
5. Group scenarios into tickets → `map.yaml` (DAG)
6. A change to shipped requirements is a new requirement document

**2. Plan** (per ticket)
1. Read snapshot on demand, navigate code
2. Write design: where, contracts, data, decisions
3. Every new decision (incl. the ticket's `nfr.md` rows still `pending`): a rule line in Doc updates + a proposed ADR record
4. Define functional tests (≥1 per scenario)
5. Write ordered steps, each with a verify command
6. Write context pack: exact files the builder may read
7. Write doc updates for snapshot + ADRs
8. On escalation, revise the plan from the failure report

**3. Build** (per ticket)
1. Follow steps in order, reading only the context pack
2. Run each step's verify command
3. Stop and report if a step can't be done as written — no improvising

**4. Verify / Escalate**
1. Run ticket's functional tests + existing suite
2. Check traceability: every scenario has a test, all pass
3. Classify failures: build / plan / spec
4. Route back with a short report, respecting retry limits

**5. Close**
1. Apply doc updates to snapshot
2. Check doc updates against actual code diff — code wins
3. Flip ADR status (proposed → accepted/rejected)
4. Mark ticket done in `map.yaml`

## Core rules
- **IDs + traceability:** `REQ-n → SC-n.m → TKT-n → FT/STEP`. Checked by script.
- **Never guess:** ambiguity → `questions.md`, skip or stop.
- **Single source of truth:** each fact lives in one file; others link.
- **Agents read only *what*:** every decision is a rule line in the snapshot. ADRs (`context/adr/ADR-n.md`) record the *why* for humans only; no agent ever reads them (tools refuse `context/adr/`), the snapshot never links them.
- **Point, don't copy:** docs reference code paths instead of duplicating code.
- **Scripts over models** for anything mechanical (checks, status flips, ordering).
- **BDD scenarios:** concrete examples; `Given` reachable via production actions; `Then` observable externally; one behavior each; glossary terms only.
- **Functional tests:** exercise real production entry points; setup via production commands, never direct DB writes; fakes only at external boundaries.
- **Tickets:** smallest set of scenarios with observable value; each scenario in exactly one ticket; ≤6 scenarios; DAG via `depends_on`.

## Test coverage
- Spec: business positives + negatives as scenarios.
- Plan: operation matrix — every operation × fixed categories (context/testing.md `categories:`); each cell FT ids or `n/a: <reason>`.
- trace-check fails on any uncovered scenario, empty cell, or FT missing from code.

## Quality ownership
| Stage | Role |
|---|---|
| Architecture | defines: code-rules.md (SOLID/DRY as concrete rules, size limits, quality gate commands), security.md, performance.md |
| Plan | designs in: Reuse + Responsibilities in Design; Quality section (security + performance, every line answered) |
| Build | follows; cannot improve or deviate |
| Verify | enforces: quality gates (tools) + review of the diff against a fixed, rule-cited checklist |
| Close | learns: new conventions found via review → code-rules.md |

## ADRs (records for humans, 2026-11-27)
- One file per decision: status, scope, source, `rule:` (the snapshot line agents follow), Decision, Why, Alternatives. No index.
- Written by Architecture (accepted) and Plan (proposed, with the rule as a Doc update); Close flips status via `fx adr`.
- No agent reads them; the Architecture page shows them with their status and history.

## Token budget rules
1. **Plan navigation:** follow `layout.md` paths; read budget (max files); grep + line ranges over whole files; log files read.
2. **Escalation limits:** 2 build tries → 1 re-plan → human. Failure reports carry only failing test + error.
3. **Spec scope:** one run per requirement document. Its prompt carries `request.md`, `context/INDEX.md` and `glossary.md`; everything else is read on demand. Tools refuse reads outside `context/` and its `RQ-n/`, writes outside `RQ-n/` + glossary, and commands other than `fx`.
4. **Snapshot size:** ~60 lines per file, split beyond; Close edits as diffs; drift scan prunes.
5. **Plan terseness:** fixed sections, no prose; snippets only for non-obvious code.
6. **Caching:** `INDEX.md` + `code-rules.md` small and stable, placed first in prompts.
7. **Build isolation:** reads only the context pack; needing more = plan defect → stop. A pack entry with a line range limits reads to that range, except for files a step creates or edits (`- file:` lines), which are always readable whole; a read that returns part of a file starts with `[path: lines a-b of n]` so the builder never mistakes a part for the whole file (2026-11-29).
8. **Skill size:** each `SKILL.md` < ~60 lines; templates loaded only when writing.
9. **Model tiering:** high model for Architecture/Spec/Plan/Verify (review); light model for Build and mechanical Close edits.
10. **Metrics:** log tokens per stage per ticket from day one.

## Runtime
- Claude Code skills: `/factory-architecture /factory-spec /factory-plan /factory-build /factory-verify /factory-close`.
- This repo = the factory. `./install.sh` links it to `~/.claude/factory` and skills to `~/.claude/skills/factory-*`.
- Target projects hold `context/` and `work/`.
- Model tiering is set by the caller (e.g. `claude -p --model …`), not by skills.

## Factory repo layout
```
skills/<stage>/SKILL.md + templates/
ARCHITECTURE.md    mermaid diagrams of this design
scripts/fx.py      map-check · trace-check · status · ready · tickets · board · retitle · set · next-ids · adr on `work` (stdlib only; `scripts/fx` symlink; env FX_DB, FX_SCOPE)
install.sh
```

## Target project layout
```
context/
  INDEX.md  stack.md  layout.md  api.md  code-rules.md  security.md  performance.md  data.md  testing.md  glossary.md  questions.md
  adr/ADR-n.md   (human-only records)
work/
  requirements/RQ-n/  request.md  reqs.md  scenarios/*.feature  nfr.md  questions.md  map.yaml
  plans/TKT-n.md
  incidents/TKT-n-<k>.md
  reports/TKT-n-build-r<rev>-<try>.md  TKT-n-verify-r<rev>-<try>.md  TKT-n-close.md  TKT-n-review-<k>.md  TKT-n-resolve-<k>.md
```

## IDs
`RQ-n` (requirement document) → `REQ-n` (reqs.md, kind F/N/Q) → `SC-n` (@tag) → `TKT-n` (map.yaml) → `OP-n` (plan operation) → `FT-<ticket>.<k>` (plan + test name) → `STEP-n` (plan).
An FT covers `SC-n` and/or `OP-n:<category>`.
`NFR-n` → `ADR-n` (by Plan). `Q-n` in questions.md. IDs are unique per project (`fx next-ids work`), never renumbered or reused.

## Ticket lifecycle
`todo → planned → built → verified → review → done` · side exits: `blocked` (human), `abandoned`.
| Stage | Sets |
|---|---|
| Plan | planned (revision: plan_tries +1) |
| Build | built + build_tries +1 (stopped: build_tries +1 only) |
| Verify | verified · planned (build retry, build_tries < 2) · todo + build_tries=0 (re-plan, plan_tries < 1) · blocked |
| Close | done · abandoned |

## Orchestration (in progress)
- **Limo = standalone app** (this repo). It hosts the agent prompts (today's skills) and builds each agent's whole context itself: its prompt + the task + its own tools. Nothing from `~/.claude`, CLAUDE.md, memory or other skills. Prompts link reference files (templates) by relative path.
- **Full solution, one repo:** anyone can clone it and run end to end (setup → add project → pipeline → MRs/PRs). Repo hosts via adapters (GitLab, GitHub).
- **Run locally, set up with mise:** `mise.toml` pins the app's tools (python, uv, node) and defines tasks (`mise run setup`, `mise run up`). Agents run commands on the host through an `Executor` interface (v1: local); in a target workspace they run via `mise exec`, so a project's own `mise.toml` installs its tools.
- **Agent loop = Messages API, self-hosted:** the Python engine runs each agent's loop with the Anthropic SDK and app-defined tools; per-agent tool allowlists enforce role limits (e.g. Build can read only its context pack).
- **Runner** (engine, no model): dispatches by ticket status (DB), one fresh agent run per stage, model per agent from config, logs token usage per run. Guard: status unchanged after a stage = stuck.
- **Ticket state in SQLite:** status + tries live in the engine DB, not `map.yaml` (which keeps definitions: id, title, scope, scenarios, deps). `fx` reads/writes the DB (stdlib `sqlite3`).
- **Scheduler: no Temporal in v1.** Durable state = SQLite (ticket state + runs table (id, ticket, agent, attempt, status, heartbeat)). On start: `running` → `interrupted`, reset workspace to the ticket branch's last commit, retry within limits. Waits (approval, CI, replies) = poll the host every few minutes (webhooks later). One ticket at a time. Behind a `Scheduler` interface so a durable engine can replace it.
- **Resolver agent** runs only when stuck (blocked, no status change, crash/timeout, limits hit, blocking question). Reads a script-built incident bundle; investigates read-only (repo + `host-query`), returns one allowlisted action as JSON, which the runner validates and applies: `retry <stage>` · `answer Q-n` · `edit-ticket` · `replan` (plan-detail fix: step order, missing path/name/type; no design change — or plan-shape fix: how to split a symbol the build could not fit under a size/complexity gate, never relaxing the rule; once per ticket on the resolver's own judgment; a replan a human asks for via Continue is always allowed) · `escalate`. A human reply that names an allowed action is the decision (`human-directed`). Prompt: `skills/resolver/`. Incident bundle: `work/incidents/TKT-n-<k>.md`; its run line says only whether the agent session crashed ("session ended normally"), and a digest of the latest report (result, failures, stop reason) says what the stage achieved.
- **Confidence:** act only with cited evidence + a known diagnosis category + `high`; else escalate. Never touches code, scenarios, accepted ADRs, retry history. Max 2 resolves per ticket. Report: `reports/TKT-n-resolve-<k>.md`.
- **Repo host (GitLab/GitHub):** each ticket mirrors to an issue (humans answer there; resolver reads replies) and gets its own MR/PR. The engine DB is the source of truth for status; the issue mirrors it.
- **Identity (Q-14):** Limo opens merge requests with its own token (bot account / app); a separate human approver approves. Adapter tests use recorded HTTP only (Q-13, ADR-12).
- **Merge = approval only:** the factory never merges on its own. Runner enables the host's "merge when approved + pipeline succeeds"; a ticket is `done` only once its MR is merged; dependents branch from the merged code.
- **Gates step:** Build gets up to 3 fix rounds in the final gates step; each round fixes everything one gate run reports (lines the ticket changed only); other steps keep one fix attempt.
- **Partial reruns:** a revision whose earlier steps passed sets `run: from-STEP-n`; Build starts there.
- **Review status:** Close sets `review` (docs ship in the same MR/PR); runner sets `done` on merge. Changes requested → runner writes `reports/TKT-n-review-<k>.md`, ticket → `todo`; Plan decides: **fix pass** if every comment fits context-pack files with no contract/data/matrix change (appends `## Fix <k>`, `run: fix-<k>`, build_tries=0) else **re-plan** (plan_tries +1). Dependents wait; others continue.
- **Cost:** every agent run logs tokens (input, output, cache read/write) × a configurable price table → $. Totals per agent, per ticket, per agent×ticket, per requirement document (its spec runs + every run on its tickets, with the document's status), overall; the Cost page filters all of them by requirement and agent. The sidebar shows the total of all projects. Agent cards show the $ of the current ticket for that agent.
- **Home page:** opens first; the chosen project at a glance: tickets by stage (to do, in progress, in review, done, blocked), requirements with done tickets and cost, what waits in the inbox, agent activity and cost per agent. Live like every page; reads existing endpoints only.
- **Runner switch:** UI button turns the runner on/off; starts off. The runner only moves tickets (plan → build → verify → close → ship); it never starts architecture or spec. Turning off lets the active run finish. While off, the loop still applies a finished resolver run (e.g. one started by inbox Continue), so its escalation reaches the inbox; it starts nothing.
- **Requirements, not features (2026-11-27):** no feature concept; one board per project. The Plan page's intake takes only a body and saves `work/requirements/RQ-n/request.md` (status `new`; editable/deletable while new). **Create tickets** runs spec on one document. Status: `new → specifying → questions | ticketed | failed (Retry) → done` (all its tickets done/abandoned). Open questions become inbox items; answering the last one resumes spec. The Plan page shows each spec run's preloaded files, on-demand reads, tokens and cost. `work/` stays local in the workspace (`.git/info/exclude`) as the agents' working copy, and a restart reset never touches it; what ships goes through review branches (see *Nothing straight to the default branch*).
- **Runner plans only queued tickets (2026-11-28):** dragging a todo ticket onto the board's Planning column (or **Queue to plan** in its details) queues it; any number can be queued, also ones still waiting on dependencies. A queued ticket shows in Planning ("queued to plan") while its status stays `todo`; dragging it back to todo dequeues it. The runner never plans an unqueued todo ticket: it continues active tickets (planned/built/verified), else plans the first queued ticket whose dependencies are done. It stays queued until done or abandoned, so a ticket sent back to todo (changes requested, replan) is planned again. **Active ticket limit:** `max_active_tickets` (`LIMO_MAX_ACTIVE_TICKETS`, default 1) caps planned + built + verified tickets per project; review and blocked do not count; at the cap step returns `ticket_limit`. Queuing never starts a run. **Board columns are stages (2026-11-29):** todo, planning, building, verifying, closing, in review, done (+ blocked, abandoned); a ticket shows in the stage it is in now (stored status = last finished stage, so `planned` shows in building) and moves on as each stage ends.
- **One worktree per ticket (2026-11-28):** each ticket gets its own git worktree at `.factory/tickets/<project>/<TKT-n>` on branch `limo/TKT-n` (the existing branch, else a new one from origin's default branch), created when the runner starts its first stage. A build whose plan says `run: all` (first build, and every plan revision) first resets the worktree's uncommitted code (keeping `work/`, dependency links and `context/adr/`), so it never builds on a failed try's half-done or out-of-order code; `fix-<k>` builds on it. Installed dependencies a fresh checkout lacks (`node_modules`, `ui/node_modules`) link to the project workspace's, refreshed on every stage start; like `work/`, these links are never committed. Plan, build, verify, close and resolver work there; spec and architecture stay in the project workspace, which stays on the default branch. The worktree's `work/` is a link to the project's shared `work/` (requirements, plans, reports, incidents); the agent tools accept paths through that link and nothing else outside the worktree. Ship commits and pushes from the worktree. A restart resets only interrupted tickets' worktrees. Once a ticket is done or abandoned, the next step deletes its worktree (the branch stays); in review it is kept for change requests. Tickets never share uncommitted code, which also makes a higher `max_active_tickets` safe.
- **Architecture page (2026-11-27):** three buttons (Init existing · Init new, asks for the stack if missing · Refresh), disabled while any run is active; architecture never runs otherwise. `context/` lives in the target repo: an architecture run commits its changes to the repo's architecture branch and pushes it, never to the default branch (see *Nothing straight to the default branch*). The page lists `context/` files (snapshot · rules · ADRs with status · questions), shows each rendered, and its git history (date, author run: architecture / Plan / Close TKT-n, message) with a diff per version; plus each run's log like spec's (preloaded files, on-demand reads, tokens, cost) and its `fixed:` report. An architecture run starts with every `context/` snapshot file already in its prompt (INDEX.md first), never `context/adr/`. A run is refused while another run is active or while earlier context commits are unpushed (a failed push shows **Push again**). Open `context/questions.md` items show on the page; sending them to the inbox is still to do.
- **Manual mode (2026-11-28):** one per-project switch, Auto (default) / Manual. In Manual, after every stage (plan, build, verify, close) the ticket waits in `awaiting approval`; the runner skips it and the inbox + ticket show **Approve** (next stage) / **Reject + note** (reruns the same stage with the note; counts toward its retry limit). Merge approval is unchanged.
- **Pipeline view (2026-11-28):** a `ticket_events` table records every status change (ticket, from, to, at, actor: runner/human/resolver, run id, note). Ticket detail shows a pipeline strip built from events + runs: stages in order, retries and resolver runs branching off their stage, approvals as their own nodes (auto or human), then MR → merged. Clicking a node opens a drawer: log, preloaded/on-demand reads, tokens, cost, report, diff, approver and time. A **Pipelines** page lists every ticket's pipeline newest first (ticket, status, one dot per stage, duration, cost); a row opens the same strip.
- **Budgets:** every ticket and every agent (per ticket) has a USD budget from configurable defaults. Reaching one stops work on the ticket and lists it in the inbox (no resolver); the user raises it and presses Continue.
- **Inbox Continue:** on an escalated ticket the user can type a response in Limo; it is posted on the issue and the resolver runs (not counted toward the limit). Issues carry status label `limo:<status>`.
- **Resolver limit (2026-11-29):** a stuck ticket goes straight to a human (no resolver run) once the resolver has tried 2 times since the ticket's latest plan revision and since the latest human reply; earlier attempts do not count, so a ticket that made progress gets the resolver again. Every escalation stores a summary that the inbox shows as its detail: the resolver's own, or for a limit escalation the trigger, status and a digest of the ticket's latest stage report (result, findings/stop reason, routing), with a trigger-specific question. Incident bundles name the latest report.
- **Agents page runs list (2026-11-29):** below the agent cards (now drawn in each agent's hue), every run newest first (`GET /api/agent-runs?limit=`, default 100): started, agent, ticket, result, cost. Result = the ticket status the run moved from → to (runs record `end_status` at finish; older runs are inferred from incidents and the next run), "stayed X" when it did not move, the resolver's action, or the failure.
- **Manual mode merged into requirements (2026-11-30):** RQ-4 (Manual mode, ADR-19/20: TKT-201–204) was built by Limo on `main`, which still had features. Ported onto `plan-page`: no feature anywhere (routes `/api/projects/{name}/tickets/{ticket}/approval|approve|reject`, `approvals` without `feature`); migrations 016–018 of `main` became `021_approvals.sql` (`main`'s numbers clashed); the gate runs in `RunService._finish` after the after-success hook; approval items join the Inbox with spec questions; ticket details (TicketView) show `TicketApproval` instead of `main`'s separate TicketDetail card; a ticket awaiting approval does not count toward the active-ticket cap (FT-201.8). Lesson: merge `plan-page` into `main` so Limo builds on current code. Board filters (TKT-205/206/207, ADR-21) came the same way and were ported (207: the filter bar above the stage columns): `?requirement=RQ-n&text=` filter the one board's tickets; `requirements` lists every RQ-n; the context audit's ADR became ADR-22.
- **Settings page (2026-11-30):** one Settings page holds every setting: **Projects** (list = the project the app shows; Add project: name, git URL, host → clone), **Repository** of the chosen project (facts; Approval mode; Test connection = git `ls-remote` of origin + host API sees the repo + token may push (GitHub `permissions.push`, GitLab access level ≥ 30) via a `RepoAccess` port; Sync workspace = fetch + fast-forward to origin's default branch; change default branch (origin must have it; workspace checks it out; new tickets start from it and MRs target it); Remove project (type its name: deletes its rows in every table, its workspace and ticket worktrees; the remote repo is untouched)), **Agents** (model per agent, Context audit switch — moved off the Agents page), **Budgets** (default ticket/agent budgets), **Engine** (read-only `.env` values; tokens only as set / not set). Sync, default branch and remove hold the workspace lock and answer 409 `project_busy` while a run of that project is queued or running; sync and branch change also refuse a dirty workspace (409 `workspace_dirty`). Later, not now: per-project limits and budgets, MR/PR options (draft, labels, reviewers, branch prefix), per-project tokens.
- **Several repos per project (2026-11-30):** a project has one or more repos. The first is the project's own clone (name = project name, holds the shared `work/`; a one-repo project works exactly as before); more are added in Settings (name, git URL, host → cloned to `.factory/repos/<project>/<repo>`; each has its own default branch, Test connection, Sync, default-branch change). Each repo keeps its own `context/`; the Architecture page runs per repo. Decisions (user, one by one): (1) **one repo per ticket**; (2) **Plan picks the repo and splits**: a plan states `repo: <name>`; a ticket that needs two or more repos is split by Plan itself in `map.yaml` into parts (first part keeps the id, others get new ids with `part_of: TKT-n` and `depends_on` for merge order; a part may have no scenarios), with one plan per part; (3) **parts are planned together and built in parallel**: Plan writes every part's plan (same design and contracts) and sets each `planned`; the runner starts a stage for every active ticket without a run, up to `max_concurrent_tickets` (default now 2; the run pool has that many workers); a ticket and its parts count as one active ticket; a part's PR opens when it reaches review, but auto-merge is only enabled once every `depends_on` ticket is done; (4) **each part verified in its own repo** (its tests, gates, FTs) against the contract in the plan; no cross-repo stage. Multi-repo plan runs work in a view dir `.factory/views/<project>/<TKT-n>/`: `work` → shared work/, `<repo>/` → that repo (the ticket's worktree if it has one, else the repo's workspace on its default branch); writes only under `work/`; preloads each repo's `context/INDEX.md`; a new ADR record goes to `work/adr/<repo>/ADR-n.md` and the engine moves it into the ticket worktree's `context/adr/` when the worktree is made. Build, verify, close and resolver work in the ticket's worktree of its repo, as before; MRs/PRs open on that repo. Issues stay on the first repo. The Add project and Add repo forms have **Test** (git `ls-remote` of the URL + host API access) before cloning. Implementation note: `work/` stays in the first repo's workspace instead of moving to a project folder (no move of existing data; one-repo projects unchanged); the first repo cannot be removed on its own.
- **git without mise (2026-12-01):** the local executor runs `git` and `glab` directly, not through `mise exec`: inside a target repo mise would read that repo's mise.toml / .tool-versions and refuse an untrusted one (or install its tools), which failed every clone of such a repo.
- **Engine version (2026-12-01):** `GET /api/version` gives the factory checkout's commit when the engine started (read from .git files) and `stale` once the checkout moved on (a pull without a restart). The sidebar shows `engine <short sha>` at the bottom (start time on hover), or a red "Restart engine" chip when stale; checked every minute.
- **Nothing straight to the default branch (2026-12-05):** every generated artifact that is checked in reaches the default branch only through a merge request/PR a human merges. The user's decisions: (1) **architecture**: each repo has one open branch `limo/architecture-<n>`; every run (in its own worktree `.factory/architecture/<project id>/<repo>`, so the repo's workspace stays on the default branch) adds its `context/` commit there and pushes it; the page shows `context/` from that branch (from the default branch when none is open) and **Create MR** opens its MR/PR into the default branch (an open one is reused); once it is merged the next run starts `limo/architecture-<n+1>`; plan and the other agents keep reading the default branch's `context/` until then. Context commits an older Limo left unpushed on the default branch move to the new branch (re-authored with the configured author) and the default branch goes back to origin. (2) **requirements and tickets**: a requirement document's folder `work/requirements/RQ-n/**` (+ `context/glossary.md`, which spec extends) is pushed to `limo/RQ-n` after every step that writes it (intake, edit, spec, an answer), built in a scratch index so no checkout changes; a failed push is kept and shown (**Push again**) and never fails the step; deleting a new document deletes its branch; **Create MR** on the Plan page opens its MR/PR. A ticket's plan and stage reports stay local (since 2026-12-06, see Plan on the Board). (3) **tickets wait for the merge** (off by default since 2026-12-06, see below): the runner plans no ticket of a requirement whose latest review branch is not merged (step reason `requirement_unmerged`); the host poll (and opening the document) reads the MR state back. Documents from before this rule (no review branch) are not held. Records: `artifact_branches` (one row per review cycle). Endpoints: `POST …/architecture/mr`, `POST …/requirements/{rq}/push`, `POST …/requirements/{rq}/mr`.
- **Architecture review feedback (2026-12-06):** while the architecture MR is open, the page lists its comments that no feedback run has applied yet (**Review feedback**) and takes typed feedback too. **Apply feedback** (a button, never automatic) starts an architecture run in mode `revise` on the same branch: its task lists each item (`MR comment <id>` or the page) after the preloaded snapshot; the agent changes only what an item asks for, checked against the code, and answers one line per item (changed / not changed and why). The engine commits `architecture: review fixes`, pushes the branch (the MR updates), marks those comments handled (`artifact_branches.last_comment_id`) and posts the run's answer on the MR, always ending with a request for review and approval: the repo's **Reviewers** (Settings, per repo, host logins; asked first) and the authors of the comments it applied (minus the signed-in user, whom Limo acts as) are @mentioned and asked to review again (GitLab: added to the MR's reviewers; GitHub: review re-requested); with no one to name (typed feedback only) it still asks, naming no one. Repeats until the MR is merged. Reading comments: every human comment (discussion notes and review bodies, the user's own included, since Limo may act with the user's glab login); Limo's own MR comments start with `<!-- limo -->` and are skipped. Host port: `merge_request_comments` (with each comment's author), `comment_merge_request`, `request_review`. Requirement MRs can get the same loop with Spec later.
- **Feedback runs fix everything they can (2026-12-06):** a revise run may read and edit the MR's own ADRs (`context/adr/`, hidden from every other agent and mode) and the repo's agent docs (`CLAUDE.md`, `AGENTS.md`, `.claude/**`, any `*.md`), never code; the engine commits only those (plus `context/`). MR settings a review asks for go in the answer's `## MR changes` (description, labels, assignee: a login or `me`) and the engine sets them on the MR/PR (host port `update_merge_request`). Only what neither can do goes under `## Needs you`: each item becomes a review to-do (`review_todos`) shown in **Needs you** on the Architecture page and in the Inbox (kind `todo`, **Done**) until marked done, and is cut from the MR reply, so the reviewer never gets a "a human should …". MR settings the host refuses also become a to-do.
- **Spec on the latest default branch (2026-12-06):** Create tickets first fetches and fast-forwards the project's clone to origin's default branch (only when it is on that branch with no tracked changes outside work/; otherwise, or offline, spec reads it as is), so merged MRs, the architecture snapshot above all, are there. Commands in Limo's clones trust the repo's mise config (`MISE_TRUSTED_CONFIG_PATHS` = the data dir) and `fx` runs without mise.
- **Tickets don't wait for the RQ MR by default (2026-12-06):** user asked to let the runner plan and build tickets as soon as they are queued, while their requirement document's MR is still open. The gate stays behind `LIMO_WAIT_FOR_REQUIREMENT_MERGE=true` (default false).
- **Escalations say what broke; Retry stage (2026-12-06):** when the resolver run itself fails, the escalation (Inbox detail) lists the failed stage run's error and the resolver's own (500 chars each), not just "resolver run failed". An escalation whose failing run was a stage offers **Retry <stage>** in the Inbox: the ticket goes back to that stage's input status and the escalation closes with no resolver run (`POST /api/inbox/{id}/retry`), for setup errors such as an unsupported model.
- **Commit author (2026-12-04):** Limo's commits (ticket work, docs, merges, rebases) carry the author git is configured with, not a fixed `Limo <limo@localhost>`: GitLab push rules ("author is not a member of the team") refused those pushes while the user's own terminal pushes went through. Each repo card in Settings has **Commit author** (name + email) saved in the clone's own git config, so its ticket worktrees share it; empty falls back to the user's global git config, and only with neither set does Limo use `Limo <limo@localhost>`.
- **Host from the Git URL (2026-12-01):** in the add project and add repo forms the Host follows the Git URL as it is typed (GitHub when the server name contains github, else GitLab); it can still be changed by hand.
- **GitLab via glab (2026-12-01):** every GitLab call can go through the glab CLI: `glab api --hostname <server of the repo's git URL> --method M --include <endpoint>` with `-f`/`-F` fields, so glab's own login and host settings apply and Limo keeps no GitLab token (status read from the `--include` status line; a glab error is a HostError with glab's message). `LIMO_GITLAB_CLIENT`: `auto` (default: `GITLAB_TOKEN` when set, else glab when installed), `glab`, `token`. With a token, Limo calls the REST API with `Authorization: Bearer` at `https://<server of the repo's git URL>/api/v4` (a self-hosted GitLab needs no setting) unless `LIMO_GITLAB_API_URL` is set. The Settings page shows GitLab: glab CLI, GITLAB_TOKEN, or not set. Git itself (clone, fetch, push) keeps using the user's git credentials. A failed clone or Test shows git's own error lines (credentials in URLs removed).
- **Plan context cuts (2026-11-30):** from the context audit of TKT-208's re-plan (25 turns, 1.0M tokens sent, $1.41 on Opus): (1) before every ticket stage the runner merges the latest default branch into the ticket branch when it merges cleanly (no uncommitted code, no conflict; the work/ link is lifted for the merge) — the re-plan ran on a branch 7 PRs behind and dug through `git show` of newer commits, and its build would have conflicted; (2) a successful command's output keeps its first 3,000 and last 1,000 chars plus a note on how to narrow it; (3) plan starts with its always-read docs preloaded (context INDEX, code-rules, security, performance, testing, layout; the ticket's map.yaml, nfr.md, questions.md, scenarios; `templates/plan.md`); (4) the plan skill asks for about 3 batched reading turns and forbids reading other refs.
- **Resolver sees current code (2026-11-30):** the ticket checkout also merges the latest default branch before a resolver run, and the bundle has a `- branch:` line (up to date, or N commits behind). TKT-209 looped: only resolver runs happened, they skipped the catch-up, read a checkout 39 commits behind, and kept doubting the human that the runs list was already on main. The catch-up also ignores untracked files (the dependency links blocked it in every worktree).
- **Answered questions unblock (2026-11-30):** a resolver `answer` on a ticket its stage stopped as `blocked` sets it back to `todo`, so plan runs again with the answer (TKT-208 stayed blocked after Q-20 was answered and bounced back to the human three times). Incident bundles say whether the ticket has a plan (`- plan: none …` → only plan can run next). The resolver maps a human "continue / unblock / move it to planned or build" to `retry` of the next stage the ticket can run (no plan → `retry plan`) instead of escalating: it cannot set statuses, and a ticket cannot skip plan.
- **Context audit (2026-11-30, ADR-22):** off by default; `mise run audit:on` / `audit:off` (or `PUT /api/context-audit`) switch it without a restart, as does the Agents page's "Context audit" button. While on, each agent session's full transcript goes to `.factory/transcripts/<run_id>.jsonl`; `mise run audit -- <run_id|TKT-n>` (or `GET /api/runs/{id}/context`, or a run's **Context** in ticket details: bars per turn, biggest reads, repeats) reports the context per turn, the fixed part (skill + tool specs + task), the reads ranked by tokens re-sent (size × later turns), repeated reads and a per-tool total. Use it to find what to shrink; delete transcripts when done.
- **Build windows (2026-11-29):** every agent turn re-sends the session's whole history, so a long build's cost grows with steps × turns (TKT-204: 95 calls, 4.1M cache-read tokens). A `run: all` / `from-STEP-n` build of more than `LIMO_BUILD_WINDOW_STEPS` (default 10) plan steps runs as one fresh session per window of steps, all in one run. Each session gets `window=STEP-a..STEP-b` (the last also `final`) and appends `- STEP-n ✅ … — files: …` to `work/reports/TKT-n-build-progress.md` (cleared at run start); the next window starts only if the window's last step is recorded as passed. Only the final window, or a window that stops, writes the build report and runs `fx set`, so a try still counts once. The run log shows a `window` mark per session; tool-call numbers keep counting across sessions.
- **Ticket size (2026-11-29):** Spec makes tickets of ≤ 4 scenarios, one layer where it can (an engine ticket before the UI ticket that needs its API), sized for a plan of ≤ 15 steps. Plan reads at most 15 code files and plans every function within code-rules.md's size limits after formatting.
- **CLI tool-call timeout (2026-11-29):** the `claude -p` session gets the engine's command timeout (+30 s) as its MCP tool-call limit (server `timeout` in the run's MCP config and `MCP_TOOL_TIMEOUT`); the CLI's own default cut a full test suite off after about a minute, and the agent saw only "The operation timed out."
- **Plan on the Board, in one run (2026-12-06):** to save tokens (each per-ticket plan re-read the same context), the user drags related todo tickets onto Planning and presses **Plan N** on that column: one plan run (`POST /api/projects/{name}/plan` → 202 run, agent `plan`, args `batch`, note = the tickets) plans every queued todo ticket that has no plan yet, in board order, with any number of tickets. It works in a plan view of every repo on its default branch (`.factory/views/<project>/batch`), writes only `work/`, and starts with each repo's always-read docs and each requirement document once. The skill plans tickets in `depends_on` order, finishes each (trace-check, `planned`) before the next, and sets a ticket it cannot plan `blocked`; tickets it did not reach stay todo for the next Plan. One batch run per project at a time (409 `plan_running`); nothing to plan → 409 `nothing_to_plan`. **The runner never writes a first plan:** it builds a planned ticket once every `depends_on` ticket is done (a part joins its ticket's build), continues built/verified tickets, and re-plans a queued todo ticket that already has a plan (a verify/review send-back or a resolver replan). Build starts on its own (Manual approval mode still holds each stage). **Ticket MRs are code only:** plans and stage reports stay in Limo's local `work/` and show in the ticket details; they no longer ship in the MR (supersedes that part of 2026-12-05).
- **Human only when really needed:** escalation = an Inbox item with the ask and diagnosis; runner continues other ready tickets. Since 2026-12-06 nothing about a stuck ticket goes to its issue (no comment, no `factory:needs-human` label, no copy of the answer) and issue comments are not read as replies: answer in the Inbox. Issues are still created per ticket with their `limo:<status>` label and title in sync.

## Build order
1. ✅ File formats (contracts between agents)
2. ✅ Skills, in pipeline order
3. ✅ Scripts
4. ✅ Orchestration design (above) + resolver prompt + fix pass
5. Limo app, built by the factory itself — doubles as the dry run
