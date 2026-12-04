# ADR-23: The agent CLI and its authentication are a setting: Claude login or ANTHROPIC_API_KEY
status: accepted
scope: agents, api, persistence, ui
supersedes: ADR-14 rule "env only `PATH` + `HOME` … no `ANTHROPIC_API_KEY`" (the rest of ADR-14 stands)
source: user decision 2026-12-04 (a machine signed in only with an API key could not run agents)

<!-- ===== L2 ===== -->
## Decision
The Settings page's **Agent CLI** section picks the CLI each `claude-cli` run starts and how it signs in:
CLI `claude` (the only one for now) and auth `login` (default) or `api_key`. The choice is one row in
`agent_cli` (`024_agent_cli.sql`), saved at `PUT /api/agent-cli` and read at each run's start (no restart);
until it is saved, `LIMO_CLAUDE_AUTH` (default `login`) applies. `AgentCliSettings.auth_env()` gives the
CLI's env on top of `PATH` + `HOME`. Its source is the engine's env overlaid by the `env` block of the
user's Claude settings (`$CLAUDE_CONFIG_DIR` or `~/.claude`, `settings.json`; `LIMO_CLAUDE_SETTINGS`
overrides the path), since the CLI runs with `--setting-sources ""` and would not read it. Only these names
pass: the company gateway (`ANTHROPIC_BASE_URL`, `ANTHROPIC_CUSTOM_HEADERS`,
`CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS`), and the CLI's config dir and network env when set
(`CLAUDE_CONFIG_DIR`, `HTTPS_PROXY`/`HTTP_PROXY`/`NO_PROXY` either case, `NODE_EXTRA_CA_CERTS`,
`NODE_USE_SYSTEM_CA`, `SSL_CERT_FILE`, `SSL_CERT_DIR`; behind a corporate proxy the CLI fails SSL without them):
- `login`: `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`) and `CLAUDE_CONFIG_DIR` when set; never the API key
- `api_key`: `ANTHROPIC_API_KEY` and/or `ANTHROPIC_AUTH_TOKEN` (engine env, `.env` or Claude's settings `env`); never the login token

### Model list
Agents' models are picked from a list, not typed: `POST /api/models/refresh` calls `<base>/v1/models` (Anthropic
or OpenAI shape, paged by `after_id`) with the same gateway, custom headers and credentials the CLI uses
(`AgentCliSettings.api_target()`), and keeps the result in `model_list` (`025_model_list.sql`); `GET /api/models`
returns it, else the built-in Claude list. A gateway may not serve the default Claude ids, so after a refresh
the pickers mark an agent's model `(not listed)` until it is switched.

## Why
ADR-14 assumed every machine has a Claude login in `~/.claude`. A machine signed in through an env var
failed every run with "Not logged in" because the stripped env dropped it, and some machines only have an
API key. Making it an explicit choice keeps the default (subscription) and makes API billing deliberate.

## Rules
- MUST pass `ANTHROPIC_API_KEY` to the CLI only when auth is `api_key`, and the login token only when `login`
- MUST refuse `api_key` with 422 `api_key_not_set` when the engine has no `ANTHROPIC_API_KEY`; a run whose
  saved choice is `api_key` but whose key is gone fails with `llm_error`
- MUST NOT pass any other env (host tokens stay out, as in ADR-14)
- network and gateway env are config, not credentials: they pass in both modes
- MUST NOT take anything else from Claude's settings (effort, compaction, telemetry, hooks stay out)

<!-- ===== L3 ===== -->
## Consequences
- runs on `api_key` are billed to that API account; the CLI's `total_cost_usd` is still what runs record
- another CLI is added as a new `cli` value with its own `auth` options

## Alternatives
- always pass `ANTHROPIC_API_KEY` when set — rejected: silently bills the API on machines that also have a login
- `LIMO_*` env only (restart to change) — rejected: the user wanted to switch it on the Settings page
