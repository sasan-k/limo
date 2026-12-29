---
name: factory-spec
description: Factory stage 1. Turn one requirement document (RQ-n) into indexed REQs, BDD scenarios, glossary terms, NFRs, open questions and tickets. Runs only when a human presses Create tickets; stops on open questions and resumes once they are answered.
argument-hint: RQ-n
---
# Spec (stage 1)

## Input
- Already in your prompt (never read them again): `work/requirements/RQ-n/request.md`, `context/INDEX.md`,
  `context/glossary.md`; on a resume also this folder's `questions.md` (with answers) and what you wrote before;
  on a revision also `feedback.md` (see Revise).
- On demand only: a `context/*.md` that INDEX.md routes to for this request's scope · `fx tickets work` (one line per existing ticket, for `depends_on`) · templates in this skill dir.
- You may read only `context/` and `work/requirements/RQ-n/`; never code or other requirement documents
  (Plan reads code). Reads are cheap only when targeted: line ranges, no browsing.
- The request may mix new features, changes and bugs: you decide what each part is.
- Pictures: the request may link screenshots as `![…](images/<name>)` (files in `work/requirements/RQ-n/images/`).
  Open each with `read_file` (you see the picture) and use what it shows. In the brief of each ticket a picture
  is about, add a line `Picture: work/requirements/RQ-n/images/<name>` so Plan and Build open it too.

## Output — `work/requirements/RQ-n/` (templates: `templates/`)
`summary.md` · `reqs.md` · `questions.md` · `nfr.md` · `scenarios/*.feature` · `map.yaml` · `tickets/TKT-n.md`
(one brief per ticket) · new terms in `context/glossary.md`.
IDs are unique across the project: get the next free ones with `fx next-ids work` once, then count up.
Never reuse or renumber an ID.

## Steps (in order; write each file before the next step)
1. **Index** → `reqs.md`. First line `# RQ-n — <short title>`. Split into atomic REQs: F (behavior),
   N (non-functional), Q (unclear). A bug becomes an F REQ for the correct behavior.
1b. **Summary** → `summary.md` (template): 3–5 plain-language bullets on what the person who asked will be
   able to do or see once it is done. No IDs, code or jargon; one line each. A human reads it to check you
   understood the request. Write it again on a resume if the answers change the picture.
2. **Glossary** → add new domain terms to `context/glossary.md`. Use only glossary terms from here on.
3. **Questions** → every Q REQ and every ambiguity → `questions.md` as `## Q-n [open] <question>` with
   `- from:`, `- blocks:` (REQ/SC ids) and `- options:`. Never guess.
   **Any `[open]` question → stop here.** End with `paused: questions`. A human answers in the inbox and
   you are run again with the answers; then continue with step 4 using them.
4. **NFRs** → every N REQ → `nfr.md` row, ADR column `pending`. Do not write ADRs: Plan decides them.
5. **Scenarios** → for each F REQ, scenarios in `scenarios/<capability>.feature`.
6. **Tickets** → `map.yaml` (`requirement: RQ-n`, then `tickets:`).
6b. **Briefs** → `tickets/TKT-n.md` for every ticket (template `ticket.md`): what the ticket changes in 1–3
   plain sentences, then what one sees after it is done, each result with a concrete example. Same rules as
   summary.md: no ids, code or jargon. A human reads it on the ticket to know what to expect.
7. **Check** → `fx map-check work` and `fx trace-check work`. Fix your files until both print OK.
   A `WARN` about a ticket's size is not a failure: keep the ticket if its scenarios belong together.

## Imported issue (request.md names `source_issue:`)
The issue is already the ticket a human wrote: accept it as it is, never split it or re-scope it.
- Exactly one ticket in map.yaml, with every scenario (the 6-scenario guideline does not apply). Its title is the
  issue's title, tidied to one line at most.
- Add only what is missing: REQs, scenarios, the brief, NFRs, glossary terms. Never drop or change what the issue
  asks for.
- Ask (step 3) only when the issue cannot be built without the answer; otherwise take its words as given and
  write each assumption in reqs.md as `- Assumed: …`.

## Revise (feedback on the tickets)
`feedback.md` holds a human's feedback on the tickets you wrote, newest last (`## Feedback n — <time>`). If its
last section has no `**Reply:**` line, this run is a revision:
- Apply that feedback to your files: reqs, scenarios, map.yaml, briefs, summary.md; ask (step 3) if it is unclear.
- You may rewrite every ticket. Keep a ticket's id when it stays about the same; a new or reshaped ticket gets a
  new id (`fx next-ids work` — old files are kept under `history/`, so never reuse an id); drop tickets the
  feedback removes (delete their briefs). Never edit `history/` or earlier feedback.
- Last, under that section, add one line `**Reply:** <what you changed, in 1–3 plain sentences>`.

## Scenario rules
- Tags: exactly one `@SC-n`, ≥ 1 `@REQ-n`. Concrete values (names, amounts, states). One behavior each.
- Given: state reached through production actions — never "in the database".
- When: one user/system action. Then: externally observable (response, event, state read back).
- Cover the happy path and each business rule's positive AND negative outcome. Technical negatives
  (auth, validation, not-found…) are NOT scenarios — Plan covers them in its operation matrix.

## Ticket rules
- Fewest tickets: every ticket costs a full plan, build and review, so start from one ticket for the whole
  request and split only when a part is worth shipping on its own first, or when the ticket gets too big: about
  6 scenarios or a plan of ~15 steps. That size is a guideline, not a limit: go past it when the scenarios
  belong together or a split would be artificial. Each ticket delivers an observable outcome.
- Keep together, never split for: a feature's API and its UI (one ticket, unless together they are far
  past that size; then the engine part first and the UI ticket `depends_on` it); a behavior and its rules, errors or
  edge cases; how filters or options combine; "still works as before" checks of the behavior being changed.
- Before writing map.yaml, merge any two tickets that together stay around that size and one `depends_on` the other.
- Each scenario in exactly one ticket. `depends_on` only when a ticket truly needs another's behavior;
  it may name tickets of earlier requirement documents.
- `scope` from INDEX.md tags. New tickets start `todo` automatically.
- Work already started: when request.md says a branch already holds code for it (details in `started.md`), give
  the one ticket whose scenarios that code covers `continues: <that branch>`; it builds on the branch and its
  brief says so. Only that branch name; at most one ticket. With one ticket only, the engine marks it anyway.

## Done when
- [ ] `summary.md` says in plain words what changes for the person who asked
- [ ] every ticket in map.yaml has a `tickets/TKT-n.md` brief with examples
- [ ] on a revision, the last feedback has your `**Reply:**`
- [ ] map-check and trace-check print OK
- [ ] No scenario uses a term missing from the glossary
- [ ] Every ambiguity is a question, not an assumption
