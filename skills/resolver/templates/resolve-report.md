---
ticket: TKT-<n>
incident: <k>
trigger: <blocked | no-transition | crash | timeout | limits | question | send-back | human-reply | human-request>
diagnosis: <transient | no-transition | answerable | underspecified | plan-detail | plan-shape | build-env | build-fix | send-back | rebuild | human-directed | other>
confidence: <high | low>
---
# Resolve report TKT-<n> #<k>

## Evidence
<!-- One item per claim: source + ≤ 5 quoted lines. -->
- `<file:line | CI job URL | issue comment URL>` — <what it shows>

## Reasoning
<!-- ≤ 3 lines: why this diagnosis and not another. -->

## Action
<!-- Exactly one JSON object. The runner validates it against the allowlist and applies it. -->
```json
{"type": "retry", "stage": "<plan|build|verify|close>", "why": "<one line>"}
```
<!-- retry build may carry "note": "<changes Build makes first, ≤ 20 lines>" and "fresh": true (rebuild from the branch's committed code) -->
<!-- every action takes "why": one line a human reads in the ticket's history
     or {"type": "answer", "question": "Q-<n>", "answer": "<one line>", "source": "<evidence>"}
     or {"type": "edit-ticket", "title": "<one line>", "source": "<evidence>"}
     or {"type": "replan", "fix": "<exact plan correction, ≤ 10 lines>", "source": "<evidence>"}
     or {"type": "fix", "note": "<what Build fixes on the open MR, ≤ 20 lines>", "why": "<one line>"}
     or {"type": "escalate", "summary": "<≤ 3 lines>", "ask": "<one question for a human>"} -->
