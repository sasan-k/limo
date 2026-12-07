---
name: factory-build
description: Factory stage 3. Implement one ticket by following its plan step by step, starting from the plan's context pack, then apply its doc updates. Also fixes MR review comments. When something outside the plan blocks it, does what is needed if highly confident (and reports it); stops only otherwise.
argument-hint: TKT-n
---
# Build (stage 3)

Follow the plan. You do not redesign or improve. When something the plan did not foresee blocks you (a missing
file, a wrong path or import, a tool or dependency version, a broken setup), fix it yourself when you are highly
confident (see **Own judgment**) and say so in the report. Stop only when you are not.

## Input
- `work/plans/TKT-n.md`
- Start from the files listed in its **Context pack** (read further only when a step needs it; see **Own judgment**):
  - file a step edits → read the whole file
  - file only imitated (`like:`) → read only its line range; no range given → read the whole file
  - file marked `read` → read it whole; it may show routes, helpers and signatures your steps need
  - files any step of this plan creates or edits (`file:` lines) are always yours to read and fix
  - a read that returns only part of a file starts with `[path: lines a-b of n]`: the rest of the
    file exists (ask for other lines when you need them); never treat that part as the whole file
- `context/INDEX.md` → **Commands** section only
- Tools: issue independent reads, lists and searches together in one turn; read line ranges when you
  know where to look. Every tool result stays in your context for every later turn. Long command output is
  cut to its head and tail: narrow a command rather than rerun it whole.

## Output
- Code and tests changed as the steps say. No commit.
- `work/reports/TKT-n-build-r<rev>-<try>.md` from `templates/build-report.md` (this skill dir)
  `<rev>` = plan `revision`; `<try>` = `build_tries` from `fx status work TKT-n` + 1

## Narrate (a human follows the run live)
A person watches your run in the ticket details and sees only these lines, so write each as one short line of
plain text, in plain words (what and why, not tool names), at these moments:
- `▶ STEP-n: <what you are about to do>` before each step (also `▶ final check`, `▶ doc updates`)
- `✅ STEP-n: <what now works>` when its verify passes
- `⚠ STEP-n: <the problem, one sentence> — trying: <your fix>` when a verify fails or something blocks you
- `↪ <file>: <the change outside the plan and why>` before an **Own judgment** change
- `⛔ <why you stop>` when you stop
Nothing else needs narrating; never repeat a line.

## Merge conflicts (before anything else)
The engine merges the latest default branch into your branch before every run. When it conflicts, the merge is
left in progress (`git status` lists the unmerged files): in each, resolve every conflict keeping both sides'
intent; leave no marker line; do not commit or abort the merge. Then go on with the task.

## Steps
Run the steps the plan's `run:` names — `all`: every STEP under Steps; `from-STEP-<n>`: STEP-n and the ones after it
(earlier steps already passed; trust their files); `fix-<k>`: only the steps under `## Fix <k>`.
For each of those steps in order:
1. Do exactly what `do:` says in `file:`. Use names, types and snippets as written;
   change a snippet only where the step says to.
2. Run its `verify` command and compare with the expected result.
   - Expected `FAIL` (test-first step) and it fails for the stated reason → pass.
3. Pass → next step. Otherwise find the cause and fix it, then re-verify: up to 3 fix attempts, each a new idea
   (never the same change twice). Still failing → stop.
   A step whose verify runs the quality gates: in each round fix everything one gate run reports (only on lines
   this ticket created or changed), then rerun the gates.

A fix changes what this step created or changed, or, under **Own judgment**, what the cause needs elsewhere.
It never changes a test's assertions or expected values.

After the last step:
1. Run lint/format.
2. Run the ticket's functional tests (test-one command per FT file).
3. A failure here → stop with the last step = `final check`.
4. **Doc updates** (the plan's `## Doc updates`; skip `none` lines): apply each to its `context/` file as a
   minimal edit (touch only the lines it concerns; never rewrite a file). Then for each ADR the plan added:
   `fx adr context ADR-n accepted` (superseded ones: `fx adr context ADR-m "superseded by ADR-n"`). You may
   read and fix ADRs when a step needs it. These ship in the ticket's MR with the code.

## Note (task has `note:` and no `review=`)
The resolver, or a human through it, gives changes to make, outside the plan if needed (e.g. bump a tool pin in
`mise.toml` / `.mise.toml` / `.tool-versions` to the version CI uses, add a missing dev dependency, correct a
step's code, a file the plan missed). Before the plan's steps: make those changes, run what the note says to
check them (commands run through `mise exec`, which installs a newly pinned tool), then follow the plan as usual
(with a correction to a step, follow the note for that step). List its changes in the report's Files changed.
The note's intent counts, not its exact words: a note that names the wrong file (`mise.toml` where the repo pins
in `.mise.toml`) or a wrong detail → apply it where it really belongs. Its check fails (the tool still shows
the old version) → find out why (`mise ls`, `which -a <tool>`, the pin's file and backend) and fix it under
**Own judgment**; stop only when you cannot.
Its `why:`, `evidence:`, `human asked:` and `from:` lines say why: context for your judgment.

## Review fix (task has `review=<k>`)
The MR is open; the `note:` lists the reviewers' new comments (`- @login: comment`) and the engine's own
findings (`- Merge conflicts with origin/<base> in: …`, `- The pipeline failed on …`). The engine pushes your
fix to the same MR and asks them to review again once the pipeline is green.
0. Merge conflicts: resolve them first (see **Merge conflicts**). A failed pipeline: reproduce it locally
   (lint, build, the failing tests) and fix the cause.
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

## Own judgment (outside the plan)
The plan leads, but it cannot foresee everything. When a step or check is blocked by something outside it, do
what is needed yourself **when you are highly confident**: you have seen the cause (an error, a file, a version),
the change is the evident fix, it stays within this ticket's purpose, and you can check it worked.
- Allowed: read and search any file of the worktree (`grep`, `list_files`; a read outside the pack is marked
  `outside the context pack`); edit or create a file the plan missed; fix a wrong path, import, name or snippet
  in a step; set a tool pin or dev dependency to the version CI or the lockfile uses (then `mise install` /
  the package manager's install); fix local setup a command needs; correct a step's `verify` command that is
  wrong (a wrong path or task name, not a weaker check).
- Never: change a test's assertions or expected values, or skip, disable or delete tests; weaken lint, type
  or gate settings; change the plan's Design (API, data model, contracts, behaviour the scenarios state) or do
  what its **Do not** list forbids; change CI pipelines, secrets or credentials; commit or push.
- Every such change goes in the report under **Deviations**: what, why (evidence), and how you checked it.
- Not confident (two plausible causes, a guess, a design question) → stop and say what you found.

## Stop (write report with result `stopped`) when
- A needed change is one you are not highly confident about, or one **Own judgment** forbids
- An instruction is impossible, ambiguous, or conflicts with the code, and no confident fix exists
- A verify still fails after 3 fix attempts

On stop, leave the code as it is (no rollback). The report names the last step that passed and what you tried.

## Rules
- Start from the context pack; read or search further only for what a step needs. Every read stays in your
  context: read line ranges when you know where to look.
- Change what the steps name, plus what **Own judgment** needs. Never add refactors, comments or extras.
- Respect the plan's **Do not** list.
- Report facts only; error excerpts ≤ 10 lines.

## Finish
- Done: `fx set work TKT-n status=built build_tries=+1`
- Stopped: `fx set work TKT-n build_tries=+1`
