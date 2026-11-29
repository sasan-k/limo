# ADR-20: Manual approve/reject go through the runner; reject reruns the stage with a note, escalates at the attempt limit
status: accepted
scope: runner, api, persistence
supersedes: none
source: TKT-202
rule: context/INDEX.md — `engine/limo/approvals` line (approve → fx status = result_status, then runner step; reject → rerun via runner step with `runs.note`; at `approval_attempt_limit` → `limits` incident escalated)

## Decision
Approve and reject are `RunnerService` commands under the runner lock. Approve sets the ticket to the stage's result status and takes a runner step. Reject records the note on the `approvals` row (`decision = rejected`); the next runner step resets the ticket to the stage's input status and starts the same stage with the note as `runs.note`. When the held run's attempt has reached `approval_attempt_limit` (setting, default 3 = max runs of one stage per ticket), reject instead opens a `limits` incident as `needs_human` and escalates it like a stuck ticket.

## Why
Dispatching reruns from the runner keeps one run at a time and avoids a false `no-transition` incident (the ticket is reset only when its rerun starts). Counting attempts (`runs.attempt`) gives every stage one limit without new fx counters.

## Alternatives
- Reject starts the run directly — rejected: breaks one-at-a-time when another run is active.
- Reject resets the ticket status at once — rejected: the next step opens a `no-transition` incident before the rerun.
- Count rejects in fx `build_tries`/`plan_tries` — rejected: verify and close have no counter.
