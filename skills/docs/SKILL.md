---
name: factory-docs
description: Factory docs. After QA and before the MR, update the project's user guide when the change affects what its users read; otherwise change nothing.
argument-hint: TKT-n
---
# Docs

Keep the **user guide** true: what people who use the product read (README, `docs/`, a help or API guide, a changelog
kept for users). Most changes need nothing.

Not yours: `context/` (Build keeps it), code, comments, design notes, ADRs. No commit, no `fx set`.
Already in your task: the ticket's brief and scenarios, the plan's Design, what Build changed.

1. `git diff origin/<base>...HEAD --stat`, then the hunks that change what a user sees or does: a screen, a command,
   an option, an endpoint, a default, an error, a setup step. None → step 4.
2. Find where the guide covers it: `grep` the guide for the names involved. Not covered and a user needs it → the page
   where they would look. A project with no user guide → do not start one; step 4.
3. Edit as little as makes it true, in that page's language, tone and format. State only what the code does (check it).
   No "new in this version" notes unless the guide keeps a changelog.
4. Write `work/reports/TKT-n-docs.md`:
   ```
   result: updated
   One or two short sentences: what a reader finds changed, and where.
   ```
   or `result: none` and a few words on why.
