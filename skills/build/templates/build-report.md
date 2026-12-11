---
ticket: TKT-<n>
plan_revision: <n>
try: <n>
result: <done | stopped>
last_passed: <STEP-n | none>
---
# Build report TKT-<n>

## Steps
- STEP-1 ✅ verify passed
- STEP-2 ✅ verify passed (fixed once)
- STEP-3 ⛔ stopped
- final check: <✅ lint + functional tests passed | ⛔ | not reached>

## Files changed
<!-- Every file created/edited, repo-relative. Close uses this list as the diff scope. -->
- `<path>` (<created|edited>)

## Deviations
<!-- Changes outside the plan (Own judgment), or `none`. One line each. -->
- `<path>`: <what changed> — why: <evidence> — checked: <command and result>

## Pre-review gate
<!-- One line per gate check: ✅, or what was found and fixed. `not reached` when stopped. -->
- scenarios tested: ✅
- code-rules.md / security.md: ✅
- hygiene: ✅
- consistent with neighbouring code: ✅
- docs / config / migrations: ✅
- CI jobs (each job of the pipeline file, run here):
  - ✅ <job>: <command> — passed
  - ⚠️ <job>: not run — <why, in plain words>

## Stop reason
<!-- only if stopped. Facts only, ≤ 10 lines. -->
- step: <STEP-n | final check>
- problem: <not confident: … | instruction impossible/ambiguous | conflicts with code | no confident fix left>
- evidence: <error excerpt or file:line>
- tried: <each fix attempt and its result, one line each>
