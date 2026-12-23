---
name: factory-plan
description: Factory stage 2. For one ticket, write a complete implementation plan (design, quality, operation matrix, functional tests, context pack, steps, doc updates) that a light model can follow without exploring. Also revises a plan after escalation.
argument-hint: TKT-n
---
# Plan (stage 2)

You are the only stage that designs. Build follows your plan literally and reads nothing else.

## Input (in this order, stop when you have enough)
Already in your task (do not read them again): the context docs of 2 and `layout.md`, the ticket's
`map.yaml`, `nfr.md`, `questions.md` and scenarios, and `templates/plan.md`.
0. Scope first: check the ticket's `scope` against the repos' `context/INDEX.md` (one `grep` for the screen,
   endpoint or name the scenarios use). It points at the wrong area or repo → correct `scope` in `map.yaml`
   (`fx map-check work` → OK) and read only where the change lives.
1. `fx tickets work` names this ticket's requirement RQ-n → `work/requirements/RQ-n/map.yaml` (this ticket),
   its scenarios in `work/requirements/RQ-n/scenarios/`, and the `nfr.md` rows its scope touches
2. Always: `context/INDEX.md`, `code-rules.md`, `security.md`, `performance.md`, `testing.md`
3. Context files the INDEX routing table names for this ticket's scope
4. Plans of `depends_on` tickets — Design section only
4b. Ticket with `continues: <branch>` in map.yaml: `work/requirements/RQ-n/started.md` (the branch's commits and
   diff). That code is already on the branch Build works on: plan only what is still missing, keep what fits,
   and name in Design what you keep and what you change.
4c. Pictures: `grep -n "^Picture:" work/requirements/RQ-n/tickets/TKT-n.md` → open each with `read_file` (you see
   it) and list each in the Context pack as `read`, so Build sees it too.
5. Code: reference files from layout.md first; grep + line ranges; ≤ 15 code files. Count them: past 15, stop
   reading and plan from what you have; a file you only need for one signature is a grep, not a read.
Revision (plan exists): read the latest `work/reports/TKT-n-verify-*.md` or `TKT-n-build-*.md`; change only what it
  requires; `revision` +1; set `run: all` (the engine resets the worktree first, so Build never resumes on code a
  failed try left half-done or out of order).
Re-plan note (task has `note:`): the resolver's correction, then `why:`, `evidence:`, `human asked:` and `from:`
  (its reports). The note's first lines are the change to make: it comes first and wins over older reports; use
  why/evidence to fix the cause everywhere the plan repeats it, not just the line named. Read the reports in
  `from:` only if the note is unclear. Keep the rest of the plan; then as Revision (`revision` +1, `run: all`).
Review (`work/reports/TKT-n-review-<k>.md` newer than the plan):
- **Fix pass** if every comment can be met by editing files already in the Context pack, with no change to
  Design contracts/data or the operation matrix → append `## Fix <k>` (template), set `run: fix-<k>`.
- Otherwise → full revision as above, `run: all`. Unclear comment → question on the MR/PR, set `blocked`, stop.

## Several repos (only when your task has a `repos:` line)
You work in a view: `work/` and one folder per repo (`<repo>/…`: its default branch, or this ticket's branch
when the ticket already has one). You may write only under `work/`.
1. Pick the repo(s) the ticket changes from each `<repo>/context/INDEX.md` (in your task); then read that repo's
   docs of Input 2–3 as `<repo>/context/…` and its code as `<repo>/…`.
2. One repo → plan as usual with `repo: <name>` in the front matter. Every path in Context pack, Steps and
   Doc updates is relative to that repo's root (no `<repo>/` prefix): Build works inside that repo only.
3. Two or more repos → split, one part per repo (a part never spans repos):
   - `fx next-ids work` for new TKT ids. In this ticket's `map.yaml`, this ticket stays the part for the repo
     the others build on (usually the API); add one entry per other part: `- id: TKT-m`, `title`, `scope`,
     `scenarios` (each scenario in exactly one part; `[]` is allowed for a part), `depends_on: [TKT-n]`
     (its PR merges after this one), `part_of: TKT-n`. Then `fx map-check work` → OK.
   - One plan per part (`work/plans/TKT-m.md`, each with its own `repo:`), all with the same
     Design › contracts lines word for word: each part is verified alone against them.
   - Finish (below) for every part; the parts build in parallel.
4. New ADR record: `work/adr/<repo>/ADR-n.md`, n from `fx next-adr work <repo>/context/adr TKT-m --repo <repo>`
   (TKT-m: the ticket that builds in that repo, the part after a split; also its `source:`); the engine moves
   it into that ticket's checkout.

## Batch (only when your task starts with `mode=batch`)
The human pressed Plan on the Board: plan every ticket in `tickets=` in this one session (the point is to read
shared context once). You work in a view of every repo on its default branch, as in Several repos (one repo
is still a `<repo>/` folder); write only under `work/`.
1. Already in your task: each repo's always-read docs and each requirement's map.yaml, nfr.md, questions.md
   and scenarios. Read routing docs and code once for all tickets; reuse what you read for the next ticket.
2. Plan the tickets in `depends_on` order: a later ticket's Design builds on an earlier one's (as Input 4).
3. Per ticket: `work/plans/TKT-n.md` with `repo:` in the front matter (paths relative to that repo, as Several
   repos 2; split across repos as Several repos 3), then Finish for that ticket before starting the next.
4. A ticket you cannot plan (a question, a conflict): its question, `fx set work TKT-n status=blocked`, and go
   on with the others. Running out of turns: finish the ticket in hand; the rest stay `todo` for the next Plan.

## Tools (every result stays in your context for every later turn, so each extra turn re-sends it all)
- Batch: decide what you need, then issue all independent reads, lists and searches in one turn. At most
  3 reading turns per ticket: requirement + routing, code files, the few signatures you still miss. Then
  read only what is still missing; never re-read a file already in your context.
- Read line ranges when you know where to look; use the `grep` tool, not `run_command grep`.
- The engine merges the latest default branch into your branch before each stage: never `git show <ref>:…`, `git diff` other refs or
  `git log` to find newer code.

## Output
`work/plans/TKT-n.md` from `templates/plan.md` (this skill dir).
Front matter `change: <type>(<scope>)` names the MR title and commit (Conventional Commits): the type that fits the
change (feat new behaviour, fix a defect, refactor, perf, test, docs, build, ci, chore) and as scope the one area of
code it changes, a short lowercase word. A split part has its own.
Front matter `complexity:` picks the model Build runs with (a human can still change it on the ticket). Judge what
Build must do with this plan, not the feature's size:
- `low` (Haiku 5.5): every step is mechanical — names, signatures and snippets given; one area, existing patterns.
- `medium` (Sonnet 5): several files or layers, some judgement within the plan (wiring, tests to make pass, a
  migration), or a fix pass on review comments.
- `high` (Opus 4.8): concurrency, security-sensitive code, tricky algorithms or data migrations, a large
  refactor, or a revision after a failed build. In doubt between two, pick the higher.
New decision (pattern, lib, protocol, data ownership, or an `nfr.md` row it touches whose ADR column is `pending`):
1. its *what* as a rule line in Doc updates for the snapshot file it belongs in — that is what agents follow;
2. a record for humans: `context/adr/ADR-n.md` from `read_ref templates/adr.md`, n from `fx next-adr work context/adr TKT-n`
   (reserved: never pick a number yourself, other tickets not merged yet may hold the next one),
   status `proposed`; set the id in the `nfr.md` row. Close accepts it. You cannot read ADRs; never try.

## Rules — design
- Follow the rules in `context/`. Conflict → write a question, set ticket `blocked`, stop.
- Reuse first: grep shared paths for existing helpers before designing new code; record what you searched.
- One responsibility per new class/module. No speculative abstractions or interfaces.
- Quality: answer every Security and Performance line; `n/a: <reason>` only if truly not applicable.

## Rules — tests
- Operation matrix: one row per operation the ticket adds or changes; every category cell filled.
- Every applicable Quality item that is testable (authz, validation, limits) has a matrix cell test.
- Functional tests: follow testing.md; each scenario and non-n/a cell covered; name contains FT id.
- Matrix and FT table agree as you write them: each matrix cell's FT id is a row of the FT table, and that
  row's Covers lists the cell (`OP-n:<category>`) and its scenarios (`SC-n`); `fx trace-check` fails otherwise.
- Test steps spell out how to read each result (exact JSON paths, e.g. the error envelope).
- Every endpoint or helper a test uses in Given/When is named with its path or module (or its file is in the pack).
- Each scenario is tested through the component, hook, handler or route that uses the code, not only a pure
  helper; wiring gets a test that fails without it. A lookup by text tests an exact match and a substring
  collision; a new cache or query key tests that the action changing the data invalidates it.

## Rules — steps
- Context pack: every file a step edits or imitates (line ranges for imitated). Nothing else.
- Ordered, one file/concern each; exact names, signatures, types; snippet only when non-obvious.
- Every function and file a step writes stays within code-rules.md's size limits after the formatter runs;
  plan a component with many parts as several small ones from the start.
- Every step has `verify` with expected result. Tests before the code they test (`FAIL: <reason>`).
- Each verify must pass with only steps ≤ n applied: a verify that starts the app or runs tests comes only after
  the wiring step that makes it start (until then verify with `types`, naming the errors expected).
- Wiring (routes, DI, registration, migrations) as explicit steps.
- Doc updates: every snapshot change, as exact lines; `none` where nothing changes.
- No prose beyond the template.

## Finish
1. `fx trace-check work TKT-n` → OK
2. `fx set work TKT-n status=planned` (revision: also `plan_tries=+1`; fix pass: `build_tries=0` instead)

## Done when
- [ ] trace-check OK; every step uses only context-pack files
- [ ] A reader with only this plan + context pack could implement it without guessing
