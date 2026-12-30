# Data
<!-- Read when adding/changing tables, fields, migrations. ≤ 60 lines. -->

## Stores
- SQLite file `.factory/state.db` (path from config; passed to `fx` as `FX_DB`) — all app state
- git: agent prompts in `skills/` (versioned by commits from the prompt editor); target code in workspaces
- files: per-project `context/` + `work/` inside each workspace (factory artifacts, owned by agents); one git worktree per active ticket in `.factory/tickets/<project>/<TKT-n>` whose `work/` links to the project's

## Conventions
- table naming: snake_case plural; column naming: snake_case
- primary keys: TEXT UUIDv4, except `tickets` (feature, id) owned by `fx`
- timestamps: TEXT ISO-8601 UTC, `created_at` / `updated_at`
- soft delete: no
- money: INTEGER micro-dollars (`cost_micros`); converted to decimal string at the API edge
- tokens: INTEGER per kind (input, output, cache_read, cache_write)

## Migrations
- tool: plain SQL files applied in order at startup; version in `schema_version` table
- location: `engine/limo/store/migrations/NNN_<name>.sql`; migrator: `engine/limo/store/db.py`
- rules: forward-only; additive changes only without an ADR
- `tickets` table schema is owned by `scripts/fx.py` (CREATE IF NOT EXISTS); migrations never alter it

## Ownership
- `<module>/repo.py` repositories (+ `store/db.py` migrator) are the only code that runs SQL; ticket state only via `fx` (`FX_DB` = this db, rows keyed `<project>/<feature>` via `FX_SCOPE`)

## Main entities
- `projects` — id, name (unique), git_url, host (github|gitlab), status, default_branch, workspace, created_at, approval_mode (auto|manual, default auto; `021_approvals.sql`) — `001_projects.sql`
- `tickets` — status + tries per (feature, ticket) — `scripts/fx.py`
- `runs` — id, project_id, agent, feature, ticket, status (queued|running|succeeded|failed), model, output, error, created_at, finished_at — `002_runs.sql` (attempt, heartbeat: planned)
- `usage` — one row per Messages API call: run_id, project_id, agent, feature, ticket, seq, model, 4 token kinds, cost_micros, priced — `004_cost.sql`; cost fixed when recorded (Q-7)
- `tool_calls` — run_id, seq, name, target, status (ok|error|rejected), summary, created_at — `002_runs.sql`
- `budget_defaults` (singleton), `ticket_budgets` (project_id, feature, ticket, agent '' = ticket), `holds` (open = `cleared_at` NULL) — `006_budgets_holds.sql`; budget reached = spent ≥ budget
- `issues` — project_id, feature, ticket (PK), number, url, last mirrored status, `body_hash` (sha256 of the description last written) — `009_issues.sql`, `032_issue_body.sql`
- `features` — project_id, name (unique per project), phase (architecture|spec|nfr|tickets) — `008_features.sql`; `runs.args` added there
- `merge_requests` — project_id, feature, ticket, number, url, branch, state (open|merged|closed), last_review_id, needs_push — `007_merge_requests.sql`
- `ticket_build_model` — project_id, ticket, model, updated_at (`040_ticket_build_model.sql`); `source` user|resolver, `reason` (`052_build_model_source.sql`)
- `incidents` — project_id, feature, ticket, k, trigger, status (open|resolved|needs_human), run_id, resolver_run_id, action — `010_incidents.sql`; `incidents.note_pending`, `ask`, `reply`, `human_input`, `last_comment_id` (`012_escalations.sql`); `runs.ticket_status` (status at dispatch), `runs.note` (replan fix or reject note in the task); `runs` finish only while queued/running; `013_runs_interrupted.sql` rebuilt `runs` (status `interrupted`, `attempt`); index `runs_agent_created` (agent, created_at) — `014_runs_agent_index.sql`
- `approvals` — run_id (PK), project_id, ticket, stage (plan|build|verify|close), result_status, created_at, decided_at (NULL = pending), attempt, decision (approved|rejected|rerun|escalated), note — `021_approvals.sql`; index `approvals_ticket`; index `approvals_pending (decided_at, created_at)` — pending approvals for the Inbox
- `prompt_saves` — agent, path, version (git sha), action (save|rollback), created_at — `015_prompt_saves.sql` (audit)
- `prices` — model (PK), input/output/cache_read/cache_write micros per MTok — `004_cost.sql`; no price → cost 0, `priced = 0`
- `queued_tickets` — project_id + ticket (PK), created_at — `018_queued_tickets.sql` (replaces `017_next_tickets.sql`); tickets the runner may plan; an entry leaves when its ticket is done or abandoned
- `agent_settings` — agent (PK), model, updated_at — `003_agent_settings.sql`
- `agent_cli` — id (PK, always 1), cli, auth (`login`|`api_key`), updated_at — `024_agent_cli.sql` (ADR-23)
- `artifact_branches` — id, project_id, repo, subject (`architecture` | `RQ-n`), branch, state (open|merged|closed), mr_number, mr_url, pushed_at, error (last push failure), created_at — `026_artifact_branches.sql`; last_comment_id (newest MR comment a revise run handled) — `027_artifact_feedback.sql`; one row per review cycle, the latest per (project, repo, subject) counts
- `repo_reviewers` — project_id, repo, reviewers (comma-separated host logins) — `029_repo_reviewers.sql`; asked to review and approve; when none is set, the commenters are asked instead
- `repo_labels` — project_id, repo, labels (newline-separated) — `035_repo_labels.sql`; put on every MR/PR Limo opens in the repo
- `repo_auto_merge` — project_id, repo (a row: the repo's MRs/PRs open with auto-merge on) — `038_repo_auto_merge.sql`
- `merge_requests.nudged_sha` — the head on which the reviewers were last asked plainly to approve — `054_mr_nudged.sql`; `stall_key` (head + what the checks said), `stall_tries` (resolver tries on it), `stall_wait_until` (the resolver asked to wait) — `055_mr_stall.sql`; `watch`, `watch_at` (what the latest check decided about a resolver hand-over, and when) — `057_mr_watch.sql`
- `engine_switches` — name, enabled, updated_at: engine switches set in Settings over their LIMO_* default, read live (`triage`, `docs`) — `056_engine_switches.sql`
- `ticket_checks` — project_id, ticket, round (QA rounds: `work/qa/TKT-n/<round>/`), fails (failed rounds in a row), fix (what Build fixes next: QA findings or a person's note), cleared (the next push may go out; used up by it), docs (last Docs result, JSON) — `060_ticket_checks.sql` (which also adds stage `qa` to `approvals`)
- `mr_log` — mr_id, at, last_at, tries, text, kind (event|check): what each MR check did about merging (auto-merge on, refused + reason, waiting, off, skipped, check failed, merged); the same line again as the latest of its kind only bumps last_at and tries; `check` rows are each check's decision (sent on, held, capped, not checked, or "Nothing to do: …" and what the MR waits for), a repeat moved to the top — `045_mr_log.sql`, `053_mr_log_kind.sql`
- `merge_requests.ruled` — 1 once the repo's MR rules (title, assignee, labels) were applied — `036_mr_ruled.sql`
- `merge_requests.seen` — JSON {comment id: body hash} of the MR comments read; an edited one counts as new — `037_mr_seen.sql`
- `review_todos` — id, project_id, repo, subject, body, link (the MR), created_at, done_at — `028_review_todos.sql`; what a feedback run left for the human (its `## Needs you` items, MR settings the host refused); open while done_at is null
- `ticket_costs` — model calls charged to a ticket that are not runs (Summarize): project_id, ticket, agent (`summary`), model, 4 token kinds, cost_micros, created_at — `050_ticket_costs.sql`; part of the ticket's cost, budget and the Cost page totals. `usage.ticket` of a token audit of one ticket (auditor run, `audit=tkt-n`) is that ticket.
- `ticket_summaries` — project_id + ticket (PK), text (the model's bullets), model, cost_micros, created_at — `031_ticket_summaries.sql`; the latest Summarize answer per ticket (a new one replaces it); each call's cost is also a `ticket_costs` row
- `model_list` — id (PK, always 1), models (JSON `[{id, label}]`), base_url, fetched_at — `025_model_list.sql`; the last list fetched from the gateway's `/v1/models` (ADR-23)
- `settings` — caps, polling interval (planned)
