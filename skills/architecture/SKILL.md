---
name: factory-architecture
description: Factory stage 0. Create or refresh the context/ snapshot (and ADR records) of a project, or apply review feedback to it. Modes - init-existing, init-new, refresh, revise. Runs only when a human starts it.
argument-hint: init-existing | init-new | refresh | revise
---
# Architecture (stage 0)

Produce a small, accurate snapshot of the project in `context/` so planners start with the right map.
- Tools: issue independent reads, lists and searches together in one turn; read line ranges when you
  know where to look. Every tool result stays in your context for every later turn.

## Output (target project)
`context/INDEX.md stack.md layout.md api.md code-rules.md security.md performance.md data.md testing.md glossary.md adr/ADR-n.md`
(a new ADR's n: `fx next-adr work context/adr TKT-0`, plus `--repo <name>` in a project of several repos; never picked by hand: tickets not merged yet may hold the next one)
+ `ui.md` (style guide) only when the project has a UI; it lists only tokens, icons and patterns the UI really uses.
Templates: `templates/` in this skill dir. Read a template only when writing that file.

## Modes
**init-existing** — codebase → snapshot
1. Read manifests, build/CI config, top-level tree, entry points. Then 1–2 reference files per layer.
   INDEX.md Commands and code-rules.md gates as in refresh step 3.
2. Fill each template from evidence only. Every rule/pattern cites a real file (`ref:`).
3. Real decisions (protocol, persistence, messaging, auth, paradigm) → a rule line in their snapshot file + an `accepted` ADR record.
4. code-rules.md: SOLID/DRY only as concrete rules seen in 2+ places; Quality gates = tools already configured
   (missing tool → `<none>` + question proposing one).

**init-new** — inputs: requirements, NFRs, chosen stack (ask user if stack missing)
1. Write the snapshot as intended structure. Mark not-yet-existing paths `(planned)`.
2. Stack, protocol, persistence, paradigm, testing harness → rule lines in the snapshot + `accepted` ADR records.

**refresh** — fix drift
1. For each context file, check its claims against the code (paths exist, refs valid, versions match).
2. Fix wrong lines, add missing modules, delete stale lines. Edit as diffs (`edit_file`), never rewrite whole files.
3. INDEX.md Commands: every CI job (the CI file and what it includes) mapped to the local command that does the
   same, plus how to start the services tests need, migrate and regenerate code; run each once to prove it.
   A gate that runs only in CI (SonarQube, CodeQL): the rules it fails MRs on → one code rule each in
   code-rules.md. Find them in its config (`sonar-project.properties`, the CI job) and in the failures past
   review fixes answered (`grep` `work/reports/*-build-review-*.md` for the gate's name).
4. Report: `fixed: <file>: <change>` lines only.

**revise** — apply review feedback (the task lists each item: an MR comment id or the page)
1. Change only what an item asks for, checked against the code like any other claim. Edit as diffs.
   You may edit `context/` (ADRs included: this MR's own records, readable in this mode), and the repo's
   agent docs: `CLAUDE.md`, `AGENTS.md`, `.claude/**`, any other `*.md`. Never code.
2. An item that is wrong, unclear or would break a rule → change nothing for it; say why.
3. MR settings (description, `Refs #N`, labels, assignee): don't say you can't; ask the engine to set them:
   ```
   ## MR changes
   labels: type::docs, area::authz
   assignee: me            (or a login)
   description:
   <the whole new description, e.g. ending with Refs #12>
   ```
4. Only what no file edit or MR setting can do (a decision, an access you lack, an unknown fact) goes under
   `## Needs you`, one `- ` line each: it goes to the human's Inbox, never to the reviewer. Never write
   "a human should …" anywhere else.
5. Final answer (posted on the MR, without the two sections above; never name the tool that runs you, say "the agent"): one line per item —
   `- <item>: <what changed in which file>` or `- <item>: not changed — <reason>`.

## Rules
- Evidence only. Unknown → `<unknown>` + a question in `context/questions.md`, never invent.
- Each file ≤ 60 lines. Larger → split (e.g. `layout/<module>.md`) and link from INDEX.md routing table.
- One fact, one file. Others link to it. The snapshot states every decision as a rule (*what*); agents read only that.
- ADRs (`templates/adr.md`) are records for humans: no agent ever reads them, you included (except in revise, to fix this MR's own). Never link to them.
- Point to code paths; never paste code except a short pattern in code-rules.md with no reference yet.
- Scope tags: only those in INDEX.md. Add a tag there first if truly needed.
- Read budget: grep/glob first; open files by line range; ≤ 30 files in init-existing.

## Done when
- [ ] Every template placeholder filled or marked `<unknown>`
- [ ] Every `ref:`/path exists (or marked `(planned)`)
- [ ] INDEX.md commands run (init-existing/refresh: run build + test once)
- [ ] Every ADR's decision is a rule line in a snapshot file
