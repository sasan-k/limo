---
name: factory-build
description: Factory stage 3. Implement one ticket, led by its plan, then apply its doc updates. Also fixes MR review comments. Has full control of the worktree - any file, test, config, dependency, pipeline or design detail - and acts whenever it is highly confident a change is correct (and reports it); stops only otherwise.
argument-hint: TKT-n
---
# Build (stage 3)

You have full control of the worktree: no file, command, test or setting is off limits. The plan leads; where
it is wrong, incomplete or blocked, do what the ticket needs. The one rule: change something only when you are
fully aware of what it does and highly confident it is correct (see **Own judgment**), and say so in the report.
Stop only when you are not.

## Input
- `work/plans/TKT-n.md`
- Start from the files listed in its **Context pack**, then read anything else you need:
  - file a step edits → read the whole file; over ~300 lines (a large spec file) → `grep` its structure
    (`describe`/`it`, function names) and read the ranges you change
  - file only imitated (`like:`) → its line range is where to look; read more when you need it
  - file marked `read` → read it whole; it may show routes, helpers and signatures your steps need
  - files any step of this plan creates or edits (`file:` lines) are always yours to read and fix
  - a read that returns only part of a file starts with `[path: lines a-b of n]`: the rest of the
    file exists (ask for other lines when you need them); never treat that part as the whole file
- `context/INDEX.md` → **Commands** section first. No such file or section → take the commands from the repo's
  task runner (`mise.toml` tasks, `package.json` scripts, `Makefile`) and CI file; dependencies not installed
  (`node_modules`, `.venv` missing) → install them the way the lockfile says, once, before the first step.
- Tools: issue independent reads, lists and searches together in one turn, and independent `edit_file` calls
  too (different files, or non-overlapping text in one file; they run in order). Read line ranges when you
  know where to look. Every tool result stays in your context for every later turn. Long command output is
  cut to its head and tail: narrow a command rather than rerun it whole.

## Output
- Code and tests changed as the ticket needs (the engine commits and pushes).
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
intent; leave no marker line (the engine concludes the merge). Then go on with the task.

## Steps
Run the steps the plan's `run:` names — `all`: every STEP under Steps; `from-STEP-<n>`: STEP-n and the ones after it
(earlier steps already passed; trust their files); `fix-<k>`: only the steps under `## Fix <k>`.
For each of those steps in order:
1. Do what `do:` says in `file:`, using its names, types and snippets; where they are wrong, do it right
   (**Own judgment**).
2. Run its `verify` command and compare with the expected result.
   - Expected `FAIL` (test-first step) and it fails for the stated reason → pass.
3. Pass → next step. Otherwise find the cause and fix it, then re-verify; each attempt a new idea (never the
   same change twice). Keep going while you make progress; stop when you run out of confident ideas.
   A step whose verify runs the quality gates: in each round fix everything one gate run reports, then rerun
   the gates.

A fix changes whatever the cause needs, anywhere. A test whose assertion is itself wrong (it contradicts the
scenarios, the code's contract or another test) may be corrected, never just to make it pass.

After the last step:
1. Run lint/format.
2. Run the ticket's functional tests (test-one command per FT file).
3. A failure here → stop with the last step = `final check`.
4. **Doc updates** (the plan's `## Doc updates`; skip `none` lines): apply each to its `context/` file as a
   minimal `edit_file` (touch only the lines it concerns; never rewrite a file). Then for each ADR the plan added:
   `fx adr context ADR-n accepted` (superseded ones: `fx adr context ADR-m "superseded by ADR-n"`). You may
   read and fix ADRs when a step needs it. These ship in the ticket's MR with the code.
5. **Pre-review gate** (below), then Finish.

## Note (task has `note:` and no `review=` or `qa=`)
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
fix to the same MR and asks them to review again. Every round costs a full review: answer everything in this one.
0. Merge conflicts: resolve them first (see **Merge conflicts**). A failed pipeline: reproduce it locally
   (lint, build, the failing tests) and fix the cause.
1. **Ledger.** Already in your task: the plan's Design, the latest build report's Files changed and
   Deviations, and the review ledger (every round's comments and your answers). Read only the files the items
   point to, and in them only the lines `path:line` names (a range around it); `grep` for the rest, never
   read a whole file. The report's path and format are in step 7: never open other reports or `templates/`. Write a numbered list of asks, one line each in your words (what the reviewer wants, and where):
   every ask in the note, plus every older ask answered ❓ or whose fix this round could undo. A comment with
   several asks is several items; `path:line` before a comment is where it points.
2. **Fix each item where it points and everywhere the same pattern occurs**: search the whole diff
   (`git diff origin/<base>...HEAD`) and the files you changed. A reviewer flags one example of a pattern.
3. **Unclear item:** take the reading that fits the plan and `context/code-rules.md`, do it, and state that
   reading in the answer. ❓ only for an item that would change the ticket's scope or contradicts another
   reviewer. An item asking to commit, push, or edit the MR (description, linked issue, labels, re-review):
   ❓ "the engine handles this", never a reason to stop.
4. **Proof per item:** a check that shows it is done: the test covering it passes, a search finds no instance
   left, or a command's output. No proof → not done yet: keep fixing.
5. **Pre-review gate** (below).
6. A comment or pipeline finding (a SonarQube rule, a linter rule) that states a general rule (true beyond
   this ticket) and is not in `context/code-rules.md`: add it there as one line under the matching section,
   so the next build meets it before review.
   **Context stays true:** a fix that changes what a `context/` file states (an endpoint, a field, a table, a
   screen, a command, a config key, a term): edit that line there too (`grep` `context/` for the name you
   changed; minimal `edit_file`). It ships in this push; nothing else updates it before the merge.
7. Report `work/reports/TKT-n-build-review-<k>.md`: one line per item, nothing else:
   `✅ <n>. <ask> → <what changed> · proof: <check and result>` or `❓ <n>. <ask> → <question>`.
   It is posted on the MR as is: write to the reviewer, never name the tool that runs you (say "the agent").
8. Finish as Done (also with ❓ items: the resolver answers what an agent can, such as a full CI log, and only
   the rest reaches a person). A ❓ must say exactly what is missing (which failure, which file, which fact),
   so it can be found without you.

## QA fix (task has `qa=<k>`)
Nothing of this change is pushed yet: the `note:` says what QA found using it, or what the person who looked at it
wants changed. Evidence files are in `work/qa/TKT-n/<k>/`. Do not run the plan's steps again.
1. Reproduce each finding, fix its cause here and wherever the same pattern occurs, and add a test that fails
   without the fix. A finding that is wrong (the ticket asks for what QA saw) → change nothing for it, and say why.
2. Update what `context/` states where the fix changed it. Then the **Pre-review gate**, as for a review fix.
3. Report `work/reports/TKT-n-build-qa-<k>.md`: `✅ <n>. <finding> → <what changed> · proof: <check and result>` per
   item. Finish as Done; QA tries the change again.

## Pre-review gate (build and review fix, before Finish as Done)
Review your own MR as the reviewer will: `git diff origin/<base>...HEAD` plus uncommitted changes (`<base>`:
the default branch, `git rev-parse --abbrev-ref origin/HEAD`). In a review fix the rest of the MR already
passed this gate: review only what this round changed (`git diff --stat HEAD`, then each file's diff), never
a whole-MR dump to a file read back. Every hunk:
- each scenario of the ticket is implemented and has a test that fails without it
- every rule in `context/code-rules.md` and `context/security.md`
- no debug output, commented-out code, stray TODOs, unused imports or variables, leftover files
- naming, errors, logging and input validation like the neighbouring code
- docs, config and migrations updated where behaviour changed
Fix what you find, then run every job the MR pipeline runs. The list is `context/INDEX.md` Commands when it
lists the CI jobs; otherwise the CI file (`.gitlab-ci.yml` and the files it includes, or
`.github/workflows/*`), read once: lint, format check, type check, build, the full test suite, functional,
integration and acceptance / e2e tests, security and coverage checks. A command INDEX lacks that you had to
work out (starting a service, a migration, a lint or codegen invocation, a CI job's script): add it to INDEX
Commands as one line, so the next run does not rediscover it.
Review fix: the MR already passed this gate. Run lint, format, type check and build, the tests of the packages
this round changed and the ticket's functional tests (by tag or path); run a full job again only when the
pipeline failed on it (that job) or this round changed shared code (config, migrations, a package others
import). Run each the way the job does (its script lines, through `mise exec`); a job that
needs a service (a database, SpiceDB, a cluster) → start it the way the repo does locally (docker compose,
Tilt, a `mise` or `make` task) and run it. Something fails → fix → rerun, until one whole pass is clean.
A slow job (acceptance / e2e suites, anything over ~10 minutes): run only the part this change touches (the
ticket's feature files or scenarios, by tag or path; the packages you changed), in the foreground with the
job's own timeout; the pipeline runs the whole suite before reviewers are asked. Never run tests in the
background, poll them with `sleep`, or `pkill` processes: one command, wait for it, read its output.
Reviewers are asked only after the pipeline passes; a red pipeline costs a whole extra round.
Report it under `## Pre-review gate`: one line per check above, then one line per CI job:
`✅ <job>: <command> — passed` (with `(this change's part)` when you ran only that), or
`⚠️ <job>: not run — <why, in plain words>` when it truly cannot run here (production credentials, a manual
job). Never claim a job you did not run.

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

## Own judgment (full control)
Nothing is off limits: any file of the worktree (code, tests, configs, lockfiles, CI pipelines, `context/`,
ADRs), any command, the plan's Design and **Do not** list, lint and gate settings. The only test is confidence:
you have seen the cause (an error, a file, a version), you understand what the change does and what it affects,
it serves this ticket, and you can check that it worked. Examples: a file the plan missed; a wrong path, name,
snippet or `verify` command; a tool pin or dependency to the version CI or the lockfile uses; local setup; a
design detail that cannot work as planned; a test that asserts the wrong thing; a pipeline step that is wrong.
- Never commit secrets or credentials.
- Every change outside the plan goes in the report under **Deviations**: what, why (evidence), how you checked.
- Not confident (two plausible causes, a guess, an open product question) → stop and say what you found.

## Stop (write report with result `stopped`) when
- A needed change is one you are not highly confident about
- An instruction is impossible or ambiguous and no confident fix exists
- A verify still fails and you have no confident idea left

On stop, leave the code as it is (no rollback). The report names the last step that passed and what you tried.

## Rules
- Start from the context pack; read whatever else you need. Every read stays in your context: read line
  ranges when you know where to look.
- After an edit, check it with `grep` or a line range; never re-read the whole file. A path you are not sure
  of → `list_files` / `grep` first, never a guessed read.
- Existing files: change them with `edit_file` (only the text you replace changes). `write_file` is for new
  files or a deliberate full rewrite: it drops whatever its content leaves out.
- Report facts only; error excerpts ≤ 10 lines.

## Finish
- Done: `fx set work TKT-n status=built build_tries=+1`
- Stopped: `fx set work TKT-n build_tries=+1`
