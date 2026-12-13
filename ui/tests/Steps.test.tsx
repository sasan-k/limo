import { expect, test } from "vitest";

import type { Run, TicketDetail } from "@/api/types";
import { steps, type Step } from "@/lib/steps";
import { turns } from "@/lib/turns";

import { detail } from "./boardFixtures";

const run = (id: string, minute: number, over: Partial<Run>): Run => ({
  ...detail().runs[0]!,
  id,
  created_at: `2026-12-12T10:${String(minute).padStart(2, "0")}:00+00:00`,
  finished_at: `2026-12-12T10:${String(minute).padStart(2, "0")}:30+00:00`,
  ...over,
});

const move = (minute: number, from: string, to: string) => ({
  at: `2026-12-12T10:${String(minute).padStart(2, "0")}:00+00:00`,
  from_status: from,
  to_status: to,
  by: "limo",
  run_id: null,
  reason: "",
});

function story() {
  const note = "1. use casefold\n2. add a test";
  const runs = [
    run("f2", 40, { agent: "build", args: "review=1", note }),
    run("f1", 30, { agent: "build", args: "review=1", note }),
    run("b1", 10, { agent: "build", output: "Built STEP-1 and STEP-2. Tests pass.\n\nMore." }),
  ];
  const moves = [
    move(50, "review", "done"),
    move(45, "verified", "review"),
    move(25, "review", "planned"),
    move(15, "verified", "review"),
  ];
  const log = [
    {
      number: 9,
      at: "2026-12-12T10:20:00+00:00",
      last_at: "2026-12-12T10:20:00+00:00",
      tries: 1,
      text: "Auto-merge turned on",
    },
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
  const d = { ...detail(), runs, moves, merge_log: log, ticket: { ...detail().ticket, mr } } as TicketDetail;
  return { d, runs, moves };
}

test("steps go by time: each push to the MR is a step, a review round before the pass that fixed it", () => {
  const { d, runs, moves } = story();
  const list = steps(d, turns(runs, moves, []));
  expect(list.map((s) => s.title)).toEqual([
    "Ticketed",
    "Build 1",
    "MR",
    "Review 1",
    "Fix review round 1",
    "Fix review round 1 · try 2",
    "MR",
    "Merged",
  ]);
  expect(list.map((s) => s.headline)).toEqual([
    "Made from RQ-1: 1 scenario",
    "Built STEP-1 and STEP-2.",
    "Opened MR #9",
    "The reviewers asked for 2 changes",
    expect.any(String),
    expect.any(String),
    "Updated MR #9",
    "MR #9 merged",
  ]);
  const first = list[2] as Extract<Step, { kind: "mr" }>;
  expect(first.log.map((e) => e.text)).toEqual(["Auto-merge turned on"]); // its lines, up to the next push
});
