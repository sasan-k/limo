import { expect, test } from "vitest";

import type { Run, TicketDetail } from "@/api/types";
import { steps } from "@/lib/steps";
import { turns } from "@/lib/turns";

import { detail } from "./boardFixtures";

const run = (id: string, minute: number, over: Partial<Run>): Run => ({
  ...detail().runs[0]!,
  id,
  created_at: `2026-12-12T10:${String(minute).padStart(2, "0")}:00+00:00`,
  finished_at: `2026-12-12T10:${String(minute).padStart(2, "0")}:30+00:00`,
  ...over,
});

test("steps: ticketed first, a review round before its first fix pass, the MR last; headlines in one line", () => {
  const runs = [
    run("f2", 40, { agent: "build", args: "review=1", note: "1. use casefold\n2. add a test" }),
    run("f1", 30, { agent: "build", args: "review=1", note: "1. use casefold\n2. add a test" }),
    run("v1", 20, { agent: "verify", status: "failed", error: "pytest: 2 failed. See the log." }),
    run("b1", 10, { agent: "build", output: "Built STEP-1 and STEP-2. Tests pass.\n\nMore." }),
  ];
  const mr = {
    number: 9,
    url: "u",
    state: "merged",
    kind: "MR",
    approved: true,
    auto_merge: "on",
    auto_merge_error: "",
  };
  const d = { ...detail(), runs, ticket: { ...detail().ticket, mr } } as TicketDetail;
  const list = steps(d, turns(runs, [], []));
  expect(list.map((s) => s.title)).toEqual([
    "Ticketed",
    "Build 1",
    "Verify 1",
    "Review 1",
    "Fix review round 1",
    "Fix review round 1 · try 2",
    "Merged",
  ]);
  expect(list[1]!.headline).toBe("Built STEP-1 and STEP-2.");
  expect(list[2]!.headline).toBe("pytest: 2 failed.");
  expect(list[3]!.headline).toBe("The reviewers asked for 2 changes");
  expect(list[6]!.headline).toBe("MR #9 merged");
});
