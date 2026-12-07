---
name: factory-build
description: Factory stage 3. Implement one ticket by following its plan step by step, reading only the plan's context pack, then apply its doc updates. Also fixes MR review comments. Stops and reports instead of improvising.
argument-hint: TKT-n
---
# Build (stage 3)

Follow the plan exactly. You do not design, explore, or improve.

## Input
- `work/plans/TKT-n.md`
- Only the files listed in its **Context pack**:
  - file a step edits → read the whole file
  - file only imitated (`like:`) → read only its line range; no range given → read the whole file
  - file marked `read` → read it whole; it may show routes, helpers and signatures your steps need
  - files any step of this plan creates or edits (`file:` lines) are always yours to read and fix
  - a read that returns only part of a file starts with `[path: lines a-b of n]`: the rest of the
    file exists, you just cannot read it; never treat that part as the whole file
- `context/INDEX.md` → **Commands** section only
- Tools: issue independent reads, lists and searches together in one turn; read line ranges when you
  know where to look. Every tool result stays in your context for every later turn. Long command output is
  cut to its head and tail: narrow a command rather than rerun it whole.

## Output
- Code and tests changed as the steps say. No commit.
- `work/reports/TKT-n-build-r<rev>-<try>.md` from `templates/build-report.md` (this skill dir)
  `<rev>` = plan `revision`; `<try>` = `build_tries` from `fx status work TKT-n` + 1

## Steps
Run the steps the plan's `run:` names — `all`: every STEP under Steps; `from-STEP-<n>`: STEP-n and the ones after it
(earlier steps already passed; trust their files); `fix-<k>`: only the steps under `## Fix <k>`.
For each of those steps in order:
1. Do exactly what `do:` says in `file:`. Use names, types and snippets as written;
   change a snippet only where the step says to.
2. Run its `verify` command and compare with the expected result.
   - Expected `FAIL` (test-first step) and it fails for the stated reason → pass.
3. Pass → next step. Otherwise one fix attempt, then re-verify. Still failing → stop.
   Exception: a step whose verify runs the quality gates gets up to 3 fix rounds; in each round fix everything
   one gate run reports (only on lines this ticket created or changed), then rerun the gates.

A fix attempt may change only lines this step created or changed.
It never changes a test's assertions or expected values.

After the last step:
1. Run lint/format.
2. Run the ticket's functional tests (test-one command per FT file).
3. A failure here → stop with the last step = `final check`.
4. **Doc updates** (the plan's `## Doc updates`; skip `none` lines): apply each to its `context/` file as a
   minimal edit (touch only the lines it concerns; never rewrite a file). Then for each ADR the plan added:
   `fx adr context ADR-n accepted` (superseded ones: `fx adr context ADR-m "superseded by ADR-n"`). Never
   read ADRs. These ship in the ticket's MR with the code.

## Note (task has `note:` and no `review=`)
The resolver, or a human through it, gives changes to make, outside the plan if needed (e.g. bump a tool pin in
`mise.toml` / `.tool-versions` to the version CI uses, add a missing dev dependency, correct a step's code, a file
the plan missed). Before the plan's steps: make exactly those changes, run what the note says to check them
(commands run through `mise exec`, which installs a newly pinned tool), then follow the plan as usual (with a
correction to a step, follow the note for that step). The note allows only what it names; list its changes in
the report's Files changed. If a change itself fails, stop and say why.
The note's change comes first; its `why:`, `evidence:`, `human asked:` and `from:` lines say why, for context
only: they allow no extra change.

## Review fix (task has `review=<k>`)
The MR is open; the `note:` lists the reviewers' new comments (`- @login: comment`) and the engine's own
findings (`- Merge conflicts with origin/<base> in: …`, `- The pipeline failed on …`). The engine pushes your
fix to the same MR and asks them to review again once the pipeline is green.
0. Merge conflicts: the merge of the default branch is already in progress (`git status` lists the files). In
   each, resolve every conflict keeping both sides' intent; leave no marker line; do not commit or abort the
   merge. A failed pipeline: reproduce it locally (lint, build, the failing tests) and fix the cause.
1. Read the plan's Design, the latest build report's Files changed, and the files the comments point to.
2. Change only what a comment asks for (code, tests, or `context/` docs); nothing else. A comment you
   cannot meet without a design change, or that is unclear: do not guess, list it under `Not done` in the report.
   A comment asking to commit, push, or edit the MR (description, linked issue, labels, re-requesting review):
   `Not done (the engine handles this)`, never a reason to stop.
3. Run lint/format, the ticket's functional tests, and the tests of every file you changed.
4. Report `work/reports/TKT-n-build-review-<k>.md`: one line per comment (done: what changed / not done: why).
   It is posted on the MR as is: write to the reviewer, never name the tool that runs you (say "the agent").
5. Finish as Done (also when some comments are `Not done`: the reviewer sees the report's answers on the MR).

## Windows (long builds)
The engine runs a long build as several fresh sessions. A task with `window=STEP-a..STEP-b`:
- Run only STEP-a to STEP-b. Earlier steps passed in an earlier session: trust their files.
- Read the `progress:` file first if it exists; it lists the earlier sessions' steps.
- Each time a step passes, rewrite the progress file with one more line at its end:
  `- STEP-n ✅ verify passed — files: <paths this step created or edited>`. The engine checks the last one.
- Without `final`: after STEP-b passes, end at once with `window done: STEP-b`. No final check, no report, no `fx set`.
- With `final`: after STEP-b, do the after-last-step checks, then write the report for all steps (earlier ones and
  their files from the progress file) and Finish.
- A stop in any window: write the report (the progress file's steps plus yours) and Finish as stopped.

## Stop (write report with result `stopped`) when
- A step needs a file not in the context pack
- An instruction is impossible, ambiguous, or conflicts with the code
- A verify still fails after one fix attempt

On stop, leave the code as it is (no rollback). The report names the last step that passed.

## Rules
- Never read files outside the context pack (and the Doc updates files). Never search the codebase. (Review
  fix: you may read and search the worktree.)
- Never change files not named in a step (or in the task's `note:`). Never add steps, refactors, comments or extras.
- Respect the plan's **Do not** list.
- Report facts only; error excerpts ≤ 10 lines.

## Finish
- Done: `fx set work TKT-n status=built build_tries=+1`
- Stopped: `fx set work TKT-n build_tries=+1`
