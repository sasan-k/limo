---
name: factory-spec
description: Factory stage 1. Turn one requirement document (RQ-n) into indexed REQs, BDD scenarios, glossary terms, NFRs, open questions and tickets. Runs only when a human presses Create tickets; stops on open questions and resumes once they are answered.
argument-hint: RQ-n
---
# Spec (stage 1)

## Input
- Already in your prompt (never read them again): `work/requirements/RQ-n/request.md`, `context/INDEX.md`,
  `context/glossary.md`; on a resume also this folder's `questions.md` (with answers) and what you wrote before.
- On demand only: a `context/*.md` that INDEX.md routes to for this request's scope · `fx tickets work` (one line per existing ticket, for `depends_on`) · templates in this skill dir.
- You may read only `context/` and `work/requirements/RQ-n/`; never code or other requirement documents
  (Plan reads code). Reads are cheap only when targeted: line ranges, no browsing.
- The request may mix new features, changes and bugs: you decide what each part is.

## Output — `work/requirements/RQ-n/` (templates: `templates/`)
`summary.md` · `reqs.md` · `questions.md` · `nfr.md` · `scenarios/*.feature` · `map.yaml` · new terms in `context/glossary.md`.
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
7. **Check** → `fx map-check work` and `fx trace-check work`. Fix your files until both print OK.

## Scenario rules
- Tags: exactly one `@SC-n`, ≥ 1 `@REQ-n`. Concrete values (names, amounts, states). One behavior each.
- Given: state reached through production actions — never "in the database".
- When: one user/system action. Then: externally observable (response, event, state read back).
- Cover the happy path and each business rule's positive AND negative outcome. Technical negatives
  (auth, validation, not-found…) are NOT scenarios — Plan covers them in its operation matrix.

## Ticket rules
- Ticket = smallest set of scenarios that delivers an observable outcome. ≤ 4 scenarios.
- One layer per ticket where you can: a UI scenario that needs data or an action the API in `context/` does not
  list gets a separate engine ticket first (the UI ticket `depends_on` it). A ticket should fit a plan of ≤ 15 steps.
- Each scenario in exactly one ticket. `depends_on` only when a ticket truly needs another's behavior;
  it may name tickets of earlier requirement documents.
- `scope` from INDEX.md tags. New tickets start `todo` automatically.

## Done when
- [ ] `summary.md` says in plain words what changes for the person who asked
- [ ] map-check and trace-check print OK
- [ ] No scenario uses a term missing from the glossary
- [ ] Every ambiguity is a question, not an assumption
