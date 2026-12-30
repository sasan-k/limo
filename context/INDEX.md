# Limo — Context Index
<!-- Always read. Keep ≤ 60 lines. Facts live in the linked files, not here. -->

## System
Limo: standalone local app that runs the factory agents (architecture, spec, plan, build, verify, close, resolver, guide)
end to end on a target project and shows them live. Single user on localhost.
Entry points: HTTP API + SSE (`engine`), web UI (`ui`), `mise` tasks, `fx` CLI (`scripts/fx.py`).

## Shape
- `skills/` — agent prompts + reference templates → loaded by `engine/limo/agents` (file read)
- `engine/limo/api` — REST + SSE → calls `runner`, `agents`, `store`, `cost` (call)
- `engine/limo/agents` — prompt registry, run service (tool loop, background worker), per-agent tools → `llm`, `executor` (call)
- `engine/limo/llm` — LLM ports; backend `claude-cli` (default): `claude_cli.py` runs local `claude -p` per run with the env `agents/agent_cli.py` picks (Claude login or `ANTHROPIC_API_KEY`, ADR-23), tools only via the engine's per-run MCP endpoint (`agents/mcp.py`, `/mcp/runs/{id}`); backend `api`: Anthropic adapter → Messages API
- `engine/limo/runner` — `loop.py`: runner switch + loop thread (while on, steps every feature; polls hosts every `host_poll_s`); startup recovery (`recovery.py`: active runs → `interrupted`, workspace reset); step: ship `review` tickets, else dispatch by ticket status via `fx` (one run at a time); poll merge requests → `agents`, `hosts`, `vcs`, `executor` (fx)
- `engine/limo/hosts` — RepoHost port (find MR by branch, open MR, auto-merge (best effort: MR recorded first; failure leaves it for a human), status; issues with label `agent:<status>` (an old `limo:` label is removed on the next change); no merge), real adapters `GitHubHost` (REST + GraphQL auto-merge) and `GitLabHost` (REST v4) behind `RoutedHost` (default; shared `hosts/http.py`), `merge_requests` + `issues` repos; issue sync runs on each step (no issue for tickets already done/abandoned when first seen)
- `engine/limo/vcs` — git via executor: ticket branches `limo/<ticket>` in worktrees (`worktrees.py`; before every stage the latest default branch is merged in when clean: `TicketWorkspaces.catch_up`), commit (never `work/`), push
- `engine/limo/incidents` — stuck detection (question, blocked, timeout, crash, no-transition), bundles in `work/<f>/incidents/`, resolver run, action parsing; actions applied: retry, answer (questions.md), edit-ticket (`fx retitle` + issue title), replan (note on next plan run; a retry build's note on the next build: the change, then why / evidence / human asked / from lines — `incidents/notes.py`), escalate/invalid → an Inbox escalation with the ask (nothing written to the issue; a failed resolver lists the real errors; Retry stage skips the resolver); after 2 resolver attempts a ticket escalates directly; human replies (inbox Continue only) start a `human-reply` incident that does not count; resolve reports in `work/<f>/reports/`
- `engine/limo/budget` — default + per-ticket/agent budgets, spend check after each Claude API call → `cost` (usage sums)
- `engine/limo/inbox` — holds: tickets waiting for a human (budget); Inbox also lists escalations and approvals (RunnerService.inbox) → `store`
- `engine/limo/approvals` — Manual mode (ADR-19, ADR-20): `gate.py` `ApprovalGate` (port `agents/ports.py` `StageGate`) holds a ticket moved to its stage result as fx `awaiting_approval` + an `approvals` row (stage, run, attempt, result_status); runner skips it; approve/reject are `RunnerService` commands: approve → result status, then step; reject (note) → next step resets to the stage input status and reruns the stage with `runs.note`; reject at `approval_attempt_limit` attempts → `limits` incident escalated → `runner/tickets`, `projects` (call)
- `engine/limo/audit` — context audit (ADR-22): `recorder.py` `ContextAudit` (switch, default on: `LIMO_CONTEXT_AUDIT`; transcripts older than `LIMO_TRANSCRIPT_DAYS` (30) deleted at start; appends each agent session's events to `.factory/transcripts/<run_id>.jsonl` while on), `analysis.py` (transcript → context report: per-turn context, fixed part, reads ranked by tokens re-sent, repeats, per tool), `python -m limo.audit <run|TKT-n>` prints it; token audit of a ticket/requirement: `costly.py` (rules: the high-cost runs by dollars, what each paid for, against the agent's usual run, priced causes, what started it), `tokens.py` (rules: runs, turns with gap and missed cache, cache refreshes with cause, waste estimates, what cannot be told), `digest.py` (`work/audits/<scope>/` digest.md · runs/ · skills/ for the auditor agent), `service.py` `TokenAuditService` ← `agents` (call)
- `engine/limo/cost` — prices, per-call usage, run cost, project totals → `store` (file)
- `engine/limo/resolver` — incident bundle, action validation/apply → `agents`, `store`, `hosts` (call)
- `engine/limo/executor` — runs commands in a workspace via `mise exec` (subprocess)
- `engine/limo/store` — SQLite; `fx` owns the `tickets` table (file)
- `engine/limo/events` — in-process `EventBus`; services publish, `api/events.py` streams SSE
- `engine/limo/architecture` — Architecture page: start runs (refused while a run is active, ticket work is uncommitted or context commits are unpushed; checks out the default branch), after success commit `context/` and push straight to the default branch (`RunService.after_success` hook, shared workspace lock with the runner); read files, history, diffs from `origin/<default>` → `agents`, `vcs`
- `engine/limo/prompts` — prompt editor: read/save/history/rollback of `skills/<agent>/` files as git commits → `vcs`, `store`
- `engine/limo/board` — project board: every ticket of every `work/requirements/RQ-n/map.yaml` via `fx board` → `runner/tickets`; filters by requirement (RQ-n) and text (title, scenario blocks, plan; ADR-21); ticket details; plan queue
- `engine/limo/cards` — agent card read model (one SQL query) → `store`
- `ui` — React SPA → `engine/limo/api` via REST + SSE (react-query, invalidated by SSE); header "Runner controls" group = Runner switch + Approval mode switch (chosen project); Board ticket details (TicketView) show TicketApproval while awaiting approval; Board filter (Requirement, Search, Clear) remembered per browser and reset when the project changes
real GitHub/GitLab adapters (TKT-18); see layout.md.

## Stack
Python 3.12 · FastAPI · SQLite · Anthropic SDK · React + TypeScript + Vite + Tailwind + shadcn/ui · mise — details: stack.md

## Routing — read on demand
| When the ticket… | Read |
|---|---|
| writes or reviews any code | code-rules.md (always) |
| plans any ticket | security.md, performance.md (always) |
| changes anything under `ui/` | ui.md |
| needs to find where things live | layout.md |
| adds/changes an endpoint, SSE event, or contract | api.md |
| adds/changes tables, fields, migrations | data.md |
| defines functional tests | testing.md |
| needs versions, libs, build/test commands | stack.md |
| uses domain terms | glossary.md |

## Commands
- setup: `mise install && mise run setup` (ends by starting Chromium; if it cannot, installs its system libraries with sudo)
- run: `mise run up`
- build: `mise run build`
- test (all): `mise run test`
- test (one): `mise run test:engine -- -k ft_<t>_<k>` · UI: `mise run test:ui -- -t "FT-<t>.<k>"` · e2e: `mise run test:e2e`
- dev servers: `mise run up` (= `up:engine` + `up:ui`; vite proxies `/api` to `LIMO_API_URL`) · API types: `mise run gen:api`
- lint/format: `mise run lint`
- quality gates: see code-rules.md › Quality gates

## Scope tags (fixed vocabulary for tickets)
`api` `persistence` `auth` `ui` `infra` `testing` `agents` `runner` `host` `cost`
