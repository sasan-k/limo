# Limo — Context Index
<!-- Always read. Keep ≤ 60 lines. Facts live in the linked files, not here. -->

## System
Limo: standalone local app that runs the factory agents (architecture, spec, plan, build, verify, close, resolver)
end to end on a target project and shows them live. Single user on localhost.
Entry points: HTTP API + SSE (`engine`), web UI (`ui`), `mise` tasks, `fx` CLI (`scripts/fx.py`).

## Shape
- `skills/` — agent prompts + reference templates → loaded by `engine/limo/agents` (file read)
- `engine/limo/api` — REST + SSE → calls `runner`, `agents`, `store`, `cost` (call)
- `engine/limo/agents` — prompt registry, run service (tool loop, background worker), per-agent tools → `llm`, `executor` (call)
- `engine/limo/llm` — LLM ports; backend `claude-cli` (default, ADR-14): `claude_cli.py` runs local `claude -p` per run, tools only via the engine's per-run MCP endpoint (`agents/mcp.py`, `/mcp/runs/{id}`); backend `api`: Anthropic adapter → Messages API (ADR-6)
- `engine/limo/runner` — `loop.py`: runner switch + loop thread (while on, steps every feature; polls hosts every `host_poll_s`); startup recovery (`recovery.py`: active runs → `interrupted`, workspace reset); step: ship `review` tickets, else dispatch by ticket status via `fx` (one run at a time); poll merge requests → `agents`, `hosts`, `vcs`, `executor` (fx)
- `engine/limo/hosts` — RepoHost port (open MR, auto-merge, status; issues with label `limo:<status>`; no merge), real adapters `GitHubHost` (REST + GraphQL auto-merge) and `GitLabHost` (REST v4) behind `RoutedHost` (default; shared `hosts/http.py`), `merge_requests` + `issues` repos; issue sync runs on each step (no issue for tickets already done/abandoned when first seen)
- `engine/limo/vcs` — git via executor: ticket branches `limo/<feature>/<ticket>`, commit (never `work/`), push
- `engine/limo/features` — intake (requirements saved to `work/<f>/requirements/`), phases architecture → spec → nfr → tickets driven by the runner
- `engine/limo/incidents` — stuck detection (question, blocked, timeout, crash, no-transition), bundles in `work/<f>/incidents/`, resolver run, action parsing; actions applied: retry, answer (questions.md), edit-ticket (`fx retitle` + issue title), replan (once; note on next plan run), escalate/invalid → label `factory:needs-human` + issue comment with the ask; after 2 resolver attempts a ticket escalates directly; human replies (issue comment via poll, or inbox Continue) start a `human-reply` incident that does not count; resolve reports in `work/<f>/reports/`
- `engine/limo/budget` — default + per-ticket/agent budgets, spend check after each Claude API call → `cost` (usage sums)
- `engine/limo/inbox` — holds: tickets waiting for a human (budget); Inbox also lists escalations and approvals (RunnerService.inbox) → `store`
- `engine/limo/approvals` — Manual mode (ADR-19, ADR-20): `gate.py` `ApprovalGate` (port `agents/ports.py` `StageGate`) holds a ticket moved to its stage result as fx `awaiting_approval` + an `approvals` row (stage, run, attempt, result_status); runner skips it; approve/reject are `RunnerService` commands: approve → result status, then step; reject (note) → next step resets to the stage input status and reruns the stage with `runs.note`; reject at `approval_attempt_limit` attempts → `limits` incident escalated → `runner/tickets`, `projects` (call)
- `engine/limo/cost` — prices, per-call usage, run cost, project totals → `store` (file)
- `engine/limo/resolver` — incident bundle, action validation/apply → `agents`, `store`, `hosts` (call)
- `engine/limo/executor` — runs commands in a workspace via `mise exec` (subprocess)
- `engine/limo/store` — SQLite; `fx` owns the `tickets` table (file)
- `engine/limo/events` — in-process `EventBus`; services publish, `api/events.py` streams SSE
- `engine/limo/prompts` — prompt editor: read/save/history/rollback of `skills/<agent>/` files as git commits → `vcs`, `store`
- `engine/limo/board` — project board: features in `work/*/map.yaml` + tickets via `fx board` → `runner/tickets`; filters by requirement (map name) and text (title, scenario blocks, plan — `board/search.py`)
- `engine/limo/cards` — agent card read model (one SQL query) → `store`
- `ui` — React SPA → `engine/limo/api` via REST + SSE (react-query, invalidated by SSE); header "Runner controls" group = Runner switch + Approval mode switch (chosen project); Board ticket Details → TicketDetail; Board filter (Requirement, Search, Clear) remembered per browser and reset when the project changes
real GitHub/GitLab adapters (TKT-18); see layout.md.

## Stack
Python 3.12 · FastAPI · SQLite · Anthropic SDK · React + TypeScript + Vite + Tailwind + shadcn/ui · mise — details: stack.md

## Routing — read on demand
| When the ticket… | Read |
|---|---|
| writes or reviews any code | code-rules.md (always) |
| plans any ticket | security.md, performance.md (always) |
| needs to find where things live | layout.md |
| adds/changes an endpoint, SSE event, or contract | api.md |
| adds/changes tables, fields, migrations | data.md |
| defines functional tests | testing.md |
| needs versions, libs, build/test commands | stack.md |
| uses domain terms | glossary.md |
| touches a scope listed in adr/INDEX.md | adr/ADR-n.md (L2 first) |

## Commands
- setup: `mise install && mise run setup`
- run: `mise run up`
- build: `mise run build`
- test (all): `mise run test`
- test (one): `mise run test:engine -- -k ft_<t>_<k>` · UI: `mise run test:ui -- -t "FT-<t>.<k>"` · e2e: `mise run test:e2e`
- dev servers: `mise run up` (= `up:engine` + `up:ui`; vite proxies `/api` to `LIMO_API_URL`) · API types: `mise run gen:api`
- lint/format: `mise run lint`
- quality gates: see code-rules.md › Quality gates

## Scope tags (fixed vocabulary for ADRs and tickets)
`api` `persistence` `auth` `ui` `infra` `testing` `agents` `runner` `host` `cost`
