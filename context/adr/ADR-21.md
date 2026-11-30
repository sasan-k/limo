# ADR-21: A ticket's requirement document is its map; board text search covers title, scenario blocks and plan
status: accepted
scope: api
supersedes: none
source: TKT-205
rule: context/glossary.md — Requirement document row; context/api.md — board line (`?requirement=&text=`)

## Decision
In Limo a ticket's requirement document is the map it is listed in, `work/<name>/map.yaml` (header `feature:` or `requirement:`), and its id is `<name>`. The board text filter matches case-insensitively, as a substring, against the ticket title, the Gherkin blocks of its SC ids in `work/<name>/features/*.feature`, and `work/<name>/plans/<id>.md`. Limo tickets have no separate description field, so the title stands in for it.

## Why
Every Limo ticket already belongs to exactly one map, and fx's map is the only place ticket definitions live. Reusing it needs no new store, and maps using the factory's `requirement:` header still parse.

## Alternatives
- Add a `requirement:` field to each ticket in map.yaml — rejected: it would duplicate the map's own identity, and fx and every map would have to change.
- Index ticket text in SQLite — rejected: it would duplicate files that fx and agents own. Reading files only on filtered requests stays within the 200 ms budget.
