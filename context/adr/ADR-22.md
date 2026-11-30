# ADR-22: Context audit records whole session transcripts on demand, off by default
status: accepted
scope: agents, api, persistence
supersedes: none
source: context-size audit (2026-11-30)
rule: context/INDEX.md — `engine/limo/audit` line (transcripts only while the switch is on; analysis reads transcripts, never the DB)

## Decision
While the context audit is on, every agent session appends its events to `.factory/transcripts/<run_id>.jsonl`: a `limo.session` header (agent, model, session number, skill prompt and tool-spec sizes, task) and then the session's stream as sent and received. The claude-cli backend writes the CLI's stream-json events; the API backend writes the same shapes. `limo/audit/analysis.py` turns a transcript into a context report: context size per turn, the fixed part (first turn), each tool result's size times the later turns that re-send it, repeated reads and a per-tool total. The switch defaults to `LIMO_CONTEXT_AUDIT` (false) and is flipped at `PUT /api/context-audit` without a restart; it is in memory and resets on restart.

## Why
Token totals per run cannot say what fills the context. Each turn re-sends the history, so a read's real cost is its size × the turns after it; only a transcript shows that. Transcripts hold whole file contents and grow fast, so they are written only while someone is auditing.

## Alternatives
- Keep `claude -p` session persistence — rejected: only the CLI backend, stored outside `.factory`, and kept for every run.
- Store full tool results in `tool_calls` — rejected: always on, and the DB grows with every file read.
