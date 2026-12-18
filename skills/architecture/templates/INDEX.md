# <Project> — Context Index
<!-- Always read. Keep ≤ 60 lines. Facts live in the linked files, not here. -->

## System
<3–5 lines: what it does, who uses it, main entry points (HTTP API, workers, CLI…)>

## Shape
<modules/services and how they talk, one line each>
- `<module>` — <owns what> → talks to `<module>` via <REST|gRPC|events|call>

## Stack
<one line, e.g. TypeScript 5 · Node 22 · NestJS · Postgres 16 · Kafka> — details: stack.md

## Routing — read on demand
| When the ticket… | Read |
|---|---|
| writes or reviews any code | code-rules.md (always) |
| plans any ticket | security.md, performance.md (always) |
| changes UI code (if ui.md exists) | ui.md |
| needs to find where things live | layout.md |
| adds/changes an endpoint, message, or contract | api.md |
| adds/changes tables, fields, migrations | data.md |
| defines functional tests | testing.md |
| needs versions, libs, build/test commands | stack.md |
| uses domain terms | glossary.md |

## Commands
- build: `<cmd>`
- test (all): `<cmd>`
- test (one): `<cmd with placeholder>`
- lint/format: `<cmd>`
- services: `<cmd that starts what tests need (database, SpiceDB, …) the way the repo does locally>`
- migrate: `<cmd>`
- codegen: `<cmd that regenerates generated files (swagger, protobuf, …) quietly, then shows what changed>`
- quality gates: see code-rules.md › Quality gates

### CI jobs (one line each: job → the local command that does the same)
- `<job>`: `<cmd>`

## Scope tags (fixed vocabulary for tickets)
`api` `persistence` `events` `auth` `ui` `infra` `testing` `<add project-specific>`
