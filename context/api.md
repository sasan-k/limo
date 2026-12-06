# API & Contracts
<!-- Read when adding/changing endpoints, SSE events, or contracts. ≤ 60 lines. -->

## Style
- protocol: REST + JSON under `/api`; live updates over SSE at `/api/events`
- contract source of truth: FastAPI-generated OpenAPI at `/api/openapi.json`; UI types generated from it
- versioning: none (single local client shipped together); breaking change = update UI in the same ticket

## Conventions
- naming: plural nouns, kebab-case paths (`/api/agents`, `/api/tickets/{id}`), snake_case JSON fields
- ids: projects/runs UUIDv4 strings; tickets keep factory ids (`TKT-n`) scoped by project + feature
- time: ISO-8601 UTC strings
- money: USD as decimal string with 6 places (`"0.012345"`); see data.md
- pagination: `?limit=&cursor=` on run/event lists; default 50, max 200
- idempotency: commands (`POST …/start`, `…/retry`) are no-ops if already in the target state

## SSE events
- envelope: `event: <type>` + `data: {"type", "at", "project_id", "payload"}`
- types: `run.started` `run.updated` `run.finished` `ticket.changed` `incident.opened` `cost.updated` `prompt.saved`
- UI reacts by invalidating the matching REST queries; payload is a hint, REST is the truth

## Errors
- shape: `{"error": {"code": "<snake_case>", "message": "<human text>"}}`
- status mapping: validation→422, not found→404, conflict / wrong state→409, external failure (Claude/host)→502

## Auth
- none in v1: engine binds to 127.0.0.1 only

## External APIs (outbound)
- Claude: local `claude -p` (default) or Messages API via anthropic SDK (backend `api`)
- inbound from agents: `POST /mcp/runs/{run_id}` JSON-RPC (MCP `initialize`, `tools/list`, `tools/call`, `ping`), Bearer run token; not in OpenAPI
- GitLab REST v4 / GitHub REST via `hosts/` adapters (httpx); tokens from config

## Reference implementations
- endpoint: `engine/limo/api/projects_routes.py`; error mapping: `engine/limo/api/errors.py`
- agents: `engine/limo/api/agents_routes.py` (`GET /api/agents`, `PUT /api/agents/{name}/model`)
- cost: `engine/limo/api/cost_routes.py` (`PUT/GET /api/prices`, `GET /api/projects/{name}/costs` incl. `per_requirement` + each row's `requirement`, `GET /api/costs/total` = all projects)
- runner: `engine/limo/api/runner_routes.py` (`POST …/features/{feature}/step` → reason started|run_active|no_ready_ticket|shipped; `POST …/features/{feature}/poll` → merged, changes_requested; `POST /api/inbox/{id}/retry` body `{"stage"?}` ∈ item `choices` (409 no_stage_to_retry); `POST /api/projects/{name}/plan` → 202 run: one batch plan run for every queued todo ticket without a plan, 409 nothing_to_plan|plan_running)
- budgets: `engine/limo/api/budget_routes.py` (`GET/PUT /api/budgets/defaults`, `GET/PUT /api/projects/{name}/features/{feature}/tickets/{ticket}/budget`)
- inbox: `engine/limo/api/inbox_routes.py` (`GET /api/inbox` → items `kind` budget|escalation|approval|todo with `link`, `stage`, `run_id`, `repo`, `subject` (approval: id = held run id; no continue; todo: a review to-do, continue without a body marks it done → reason `done`); `POST /api/inbox/{id}/retry` (escalation whose failed run was a stage: the ticket goes back to that stage's input status, the escalation closes, no resolver run → step result; escalations carry `stage` = that stage; 404 `hold_not_found`, 409 `no_stage_to_retry`); `POST /api/inbox/{id}/continue` body `{"response"}` required for escalations → runner step; 422 `response_required`)
- features: `engine/limo/api/features_routes.py` (`POST/GET /api/projects/{name}/features`); step reason `stage_failed`; runs carry `args` (e.g. `mode=init-existing`)
- incidents: `engine/limo/api/incidents_routes.py` (`GET …/features/{feature}/incidents`); step reasons `resolving`, `resolved`, `needs_human`
- runs: `engine/limo/api/runs_routes.py` (`POST /api/projects/{name}/runs`, `GET /api/runs/{id}`, `GET /api/runs/{id}/tool-calls`, `GET /api/runs/{id}/report` (text/plain report of a plan/build/verify/close run: newest `work/plans/<t>.md` or `work/reports/<t>-<stage>-*.md` (in the ticket's worktree) written since the run started, ≤ 256 KB; 404 `run_not_found`|`report_not_found`) — `engine/limo/agents/reports.py`)
- agent CLI: `engine/limo/api/agent_cli_routes.py` (`GET|PUT /api/agent-cli` `{cli: claude, auth: login|api_key}` → + `api_key_set`; saved in `agent_cli`, default `LIMO_CLAUDE_AUTH`; 422 `api_key_not_set`) — `engine/limo/agents/agent_cli.py` (ADR-23); models: `GET /api/models` → `{models: [{id, label}], source: built-in|fetched, base_url, fetched_at}`, `POST /api/models/refresh` (fetches `<gateway>/v1/models` with the CLI's credentials; 502 `models_fetch_failed`, 422 `api_key_not_set`) — `engine/limo/agents/model_list.py`
- context audit: `engine/limo/api/audit_routes.py` (`GET|PUT /api/context-audit` `{enabled}` — switch, in memory, default `LIMO_CONTEXT_AUDIT`; `GET /api/runs/{id}/context` → context report of the run's transcript; 404 `transcript_not_found`) — `engine/limo/audit` (ADR-22)
- prompts: `engine/limo/api/prompts_routes.py` (`GET /api/agents/{name}/files`; `GET|PUT …/file?path=`; `GET …/history?path=`; `POST …/rollback?path=`; 409 `version_conflict`|`git_failed`)
- runner switch: `engine/limo/api/switch_routes.py` (`GET/PUT /api/runner` `{"enabled"}`; in memory, off at start; loop in `engine/limo/runner/loop.py`; while off it only applies finished resolver runs)
- board: `engine/limo/api/board_routes.py` (`GET /api/projects/{name}/board?requirement=&text=` → statuses + `requirements` (every RQ-n with a map, in number order, unfiltered) + every ticket of every `work/requirements/RQ-n/map.yaml` from `fx board` (id, title, requirement, status, scope, scenarios, depends_on, tries, `mr`: newest MR/PR {number, url, state, kind PR|MR} or null); `requirement` keeps that RQ-n's tickets (unknown → `tickets: []`), `text` keeps tickets whose title, scenario blocks or plan contain it case-insensitively (blank = no filter), both → AND; 422 `validation_error` for requirement not `^[A-Za-z0-9._-]{1,100}$` or text > 200 (ADR-21); `GET /api/projects/{name}/board/{TKT-n}` → that ticket + its scenarios' Gherkin, `work/plans/TKT-n.md` (or null) and its runs newest first; 404 `ticket_not_found`; 409 `map_invalid`; `PUT /api/projects/{name}/board/queue/{TKT-n}` queues a todo ticket for the runner → board (`queued`: queued todo tickets; 404 `ticket_not_found`, 409 `ticket_not_todo`); `DELETE …/board/queue/{TKT-n}` dequeues it)
- architecture: `engine/limo/api/architecture_routes.py` (`GET /api/projects/{name}/architecture` → branch, `context/` files on `origin/<default>` with group snapshot|rules|decisions|questions + ADR status, latest 5 architecture runs with tool calls, `blocked` reason, `unpushed` count; `POST …/architecture/runs` `{"mode": init-existing|init-new|refresh|revise, "stack"?, "feedback"? (≤ 5000)}` → 202 Run, 409 `architecture_blocked`; revise: 409 `nothing_to_revise` (no pushed open branch), 422 `no_feedback` (no new MR comment and nothing typed); `POST …/architecture/push` → overview, 409 `nothing_to_push`, 502 `git_failed`; `POST …/architecture/mr` → overview (opens or reuses the open architecture branch's MR/PR; 409 `nothing_to_review`|`branch_not_pushed`, 502 `host_error`); overview also has `base` (default branch) and `review` {branch, pushed, error, state open|merged|closed, mr_number, mr_url} or null, `feedback` [{id, body}] (MR comments no revise run has applied), `todos` [{id, body}] (open review to-dos: what feedback runs left for the human) — files come from the open branch `limo/architecture-<n>`, else the default branch; `GET …/architecture/file|history?path=context/…md`, `GET …/architecture/diff?path=&version=<sha>`; 404 `file_not_found`|`version_not_found`)
- requirements: `engine/limo/api/requirements_routes.py` (`GET|POST /api/projects/{name}/requirements`, `GET|PUT|DELETE …/requirements/{RQ-n}`, `POST …/{RQ-n}/spec` → 202 Run; each Requirement has `review` (as architecture's) for its branch `limo/RQ-n`, which every step that writes its files pushes to; `POST …/{RQ-n}/push` → Requirement (502 `git_failed`); `POST …/{RQ-n}/mr` → Requirement (409 `nothing_to_review`|`branch_not_pushed`, 502 `host_error`); runner step reason `requirement_unmerged` while the only ready tickets belong to unmerged documents, only with `LIMO_WAIT_FOR_REQUIREMENT_MERGE=true`)
- agent cards: `engine/limo/api/cards_routes.py` (`GET /api/agent-cards` → 7 cards in AGENT_NAMES order; state idle|active|stuck)
- project settings: `engine/limo/api/projects_routes.py` + `engine/limo/projects/admin.py` (`POST /api/projects/check` `{git_url, host}` → `{ok, checks: [{name: git|host|push, ok, detail}]}` without cloning; `DELETE /api/projects/{name}` → 204; repos: `GET|POST /api/projects/{name}/repos` (Repo `{name, git_url, host, default_branch, workspace, created_at, primary}`, first repo = the project's own clone, first in the list; 409 `repo_exists`, 422 `reserved_name` for `work`), `DELETE …/repos/{repo}` (409 `primary_repo`|`repo_in_use`), `GET …/repos/{repo}/connection` (always 200), `POST …/repos/{repo}/sync` → `{default_branch, pulled}` (409 `workspace_off_branch`|`workspace_dirty`|`not_fast_forward`), `PUT …/repos/{repo}/default-branch` `{"branch"}` → Repo (422 `branch_not_found`), `GET|PUT …/repos/{repo}/commit-author` `{name, email}` → `{name, email, scope: repo|user|none}` (the clone's own `git config --local user.*`; both empty drops it; half an author or a bad email 422), `GET|PUT …/repos/{repo}/reviewers` `{reviewers: [login]}` (≤ 10, `@` dropped, 422 on a bad login; asked to review and approve along with the commenters); 404 `repo_not_found`; sync/branch/delete 409 `project_busy` while the project has a queued or running run, 502 `git_failed`; architecture endpoints take `?repo=<name>` (none: the first repo; a run's args get `repo=<name>`); board tickets carry `repo` (from the plan's `repo:` line) and `part_of`); engine settings: `engine/limo/api/engine_routes.py` (`GET /api/engine-settings` → tokens as `*_set` booleans, backend, limits, timeouts, data dir)
- approval mode: `engine/limo/api/projects_routes.py` (`GET/PUT /api/projects/{name}/approval-mode` `{"approval_mode": "auto"|"manual"}`, default auto, also on `Project`); approvals: `engine/limo/api/approvals_routes.py` (`GET /api/projects/{name}/tickets/{ticket}/approval` → `{run_id, ticket, stage, result_status, created_at, attempt}`, 404 `approval_not_found`; `POST …/approve`, `POST …/reject` `{"note"}` (1–500) → StepResult, 409 `not_awaiting_approval`, reject at limit → reason `needs_human`)
- SSE: `engine/limo/api/events.py` (`GET /api/events`; first line `: connected`, `: ping` every `sse_heartbeat_s`); published now: run.started, run.updated, run.finished, cost.updated, incident.opened, prompt.saved via `EventBus` (`limo/events/bus.py`)
