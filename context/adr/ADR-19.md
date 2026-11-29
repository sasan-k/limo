# ADR-19: Manual approval gate runs in the run worker before a stage run is marked succeeded
status: accepted
scope: runner, persistence, api
supersedes: none
source: TKT-201
rule: context/INDEX.md — `engine/limo/approvals` line (gate via `agents/ports.py` `StageGate`, status `awaiting_approval` in fx, stage result kept in `approvals.result_status`)

## Decision
Each project has `projects.approval_mode` (auto|manual, default auto). In Manual, `RunService` calls an injected
`StageGate` just before it records a plan/build/verify/close run as succeeded; if the agent moved the ticket to that
stage's result status (planned|built|verified|review), the gate sets the fx status `awaiting_approval` and stores
the stage, run and result status in a new `approvals` table, which approve (TKT-202) restores.

## Why
Gating before the run counts as finished leaves no window where the runner (which waits while a run is active) could
dispatch the next stage, and the mode is read when the stage finishes, as REQ-73 asks.

## Alternatives
- Gate in the runner step after the run finished — rejected because the mode would be read at the next step, not at finish, and the stage result must be inferred from run history.
- Agents set `awaiting_approval` themselves — rejected because prompts would need to know the project mode and could skip the gate.
- A hold (`holds` table) instead of a ticket status — rejected because the Board must show "awaiting approval" as a status column (REQ-83) and the stage result must survive.
