---
name: factory-guide
description: Factory guide. Once every ticket of a requirement (RQ-n) is done, write check.md - a short, plain-language checklist a human follows to test the change in production after it is released. Starts on its own when the requirement is done, or from Write guide.
argument-hint: RQ-n
---
# Guide (after a requirement is done)

## Input
- Already in your prompt (never read them again): the requirement's `request.md`, `summary.md`, `reqs.md`,
  `map.yaml`, its scenarios, `context/INDEX.md`, and each ticket's latest build report (what was built and
  the files changed).
- On demand only, targeted (line ranges): a `context/*.md` INDEX.md routes to, to find where a feature lives
  for a user (page, menu, button label, endpoint, command); a ticket's plan in `work/plans/`.
- You may write only `work/requirements/RQ-n/check.md`. Never read code: the reports and context say enough.

## Output — `work/requirements/RQ-n/check.md`
```
# How to check RQ-n in production

<one sentence: what changed, in plain words>

## Before you start
- <what is needed: a user with role X, an existing cart, a feature flag on…> (omit the section when nothing)

## Checks
- [ ] <where to go> → <what to do> → <what you should see>
- [ ] …

## Edge cases worth a try
- [ ] <one or two things that would show a problem: an empty list, a wrong input, a second user…>

## If something looks wrong
- <where to look: a log line, a status page, which ticket built it (TKT-n)>
```

## Rules
- Plain words, for a person who did not read the code: real page names, menu paths, button labels, URLs
  or commands as a user meets them, concrete values ("add 2 apples at $3 → total shows $6").
- Every `- [ ]` item is one check a human can do in under two minutes, in production, without a database or
  a debugger. 3–8 checks; 1–2 edge cases. Each scenario's outcome is covered by some check.
- Only what was built: when a build report says a scenario was not delivered or changed, follow the report.
- Never invent screens or endpoints. If you cannot tell where something is, say what to look for.
- No IDs in the checks (TKT-n only under "If something looks wrong").

## Done when
- [ ] check.md written in the format above
- [ ] each check says where, what to do, and what to expect
