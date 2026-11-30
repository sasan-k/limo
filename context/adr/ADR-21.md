# ADR-21: Board filters by requirement document and by text over title, scenario blocks and plan
status: accepted
scope: api
supersedes: none
source: TKT-205
rule: context/api.md — board line (`?requirement=&text=`)

## Decision
`GET /api/projects/{name}/board` takes `requirement` (an RQ-n id) and `text`. `requirement` keeps the tickets whose `requirement` is that id; `text` keeps tickets whose title, Gherkin blocks of their SC ids (`work/requirements/RQ-n/scenarios/*.feature`) or plan (`work/plans/TKT-n.md`) contain it, case-insensitively as a substring. Blank text is no filter; both set → AND. The board always lists every requirement document with a map in `requirements`, unfiltered. Tickets have no separate description field, so the title stands in for it.

## Why
Ticket definitions already live in each RQ-n's `map.yaml` with their requirement; reading scenario and plan files only on filtered requests needs no new store and stays within the 200 ms budget.

## Alternatives
- Index ticket text in SQLite — rejected: it would duplicate files that fx and agents own.

(Built on `main` as TKT-205/206 against features (`work/<name>/map.yaml`); ported to requirements on `plan-page`.)
