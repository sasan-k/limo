import { expect, test } from "vitest";

import { reportParts } from "@/lib/report";

const BUILD = `---
ticket: TKT-46
result: stopped
---
# Build report TKT-46

## Steps
- STEP-1 ✅ verify passed

## Files changed
<!-- Every file created/edited -->
- \`tests/roles.feature\` (edited)

## Deviations
- none

## Pre-review gate
- scenarios tested: ✅
- CI jobs:
  - ⚠️ acceptance: not run — needs the staging database

## Stop reason
- problem: no confident fix left
`;

test("a build report shows why it stopped, its quality gate and what changed; empty parts are left out", () => {
  const parts = reportParts("build", BUILD);
  expect(parts.map((p) => p.title)).toEqual(["Why it stopped", "Quality gate", "What changed"]);
  expect(parts[1]!.text).toContain("⚠️ acceptance: not run");
  expect(parts[2]!.text).toBe("- `tests/roles.feature` (edited)"); // the template's comment dropped
});

test("a verify report shows its results and failures; other agents show nothing", () => {
  const md =
    "# Verify report\n\n## Results\n- gates: lint ✅\n\n## Failures & findings\n### FT-1\n- why: off by one\n";
  expect(reportParts("verify", md).map((p) => p.title)).toEqual(["Results", "Failures and findings"]);
  expect(reportParts("plan", md)).toEqual([]);
});
