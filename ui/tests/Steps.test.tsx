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

const at = (minute: number) => `2026-12-12T10:${String(minute).padStart(2, "0")}:00+00:00`;

const move = (minute: number, from: string, to: string, reason = "") => ({
  at: at(minute),
  from_status: from,
  to_status: to,
  by: "limo",
  run_id: null,
  reason,
});

const line = (minute: number, text: string) => ({
  number: 9,
  at: at(minute),
  last_at: at(minute),
  tries: 1,
  text,
});

const LOG = [
  line(55, "Merged"),
  line(51, "Auto-merge turned on"),
  line(50, "Approved"),
  line(41, "Asked to review the fix again, with the answers of round 2"),
  line(26, "Asked to review the fix again, with the answers of round 1"),
  line(17, "The host refused auto-merge; tried again on each check: no pipeline"),
  line(16, "Asked @ana to review"),
  line(15, "Opened !9"),
];

/** Ticketed → Build → MR opened → review comments → fix → MR updated → red pipeline → fix → MR updated →
 * approved → merged → closed. */
function story() {
  const note = "1. use casefold\n2. add a test";
  const runs = [
    run("f2", 36, { agent: "build", args: "review=2", note: "The pipeline failed on abc." }),
    run("f1", 21, { agent: "build", args: "review=1", note }),
    run("b1", 10, { agent: "build", output: "Built STEP-1 and STEP-2. Tests pass.\n\nMore." }),
  ];
  const moves = [
    move(55, "review", "done", "MR !9 merged"),
    move(40, "verified", "review"),
    move(35, "review", "planned", "MR !9: pipeline failed: Build fixes it"),
    move(25, "verified", "review"),
    move(20, "review", "planned", "New comments on MR !9 from @ana: Build fixes them"),
    move(15, "verified", "review"),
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
  const ticket = { ...detail().ticket, mr, status: "done", issue: { number: 4, url: "i" } };
  const d = {
    ...detail(),
    runs,
    moves,
    merge_log: LOG,
    ticket,
    ticketed_at: at(1),
  } as TicketDetail;
  return { d, runs, moves };
}

test("every step goes by time with a short line on what was done", () => {
  const { d, runs, moves } = story();
  const list = steps(d, turns(runs, moves, []));
  expect(list.map((s) => [s.title, s.headline])).toEqual([
    ["Ticketed", "Made from RQ-1: 1 scenario"],
    ["Build 1", "Built STEP-1 and STEP-2."],
    ["MR opened", "Opened MR #9 · asked for review · auto-merge refused"],
    ["Review", "@ana asked for 2 changes: Build fixes them"],
    ["Build 2", expect.any(String)],
    ["MR updated", "Pushed the fix to MR #9 · asked for review"],
    ["Build failed", "The pipeline failed: Build fixes it"],
    ["Build 3", expect.any(String)],
    ["MR updated", "Pushed the fix to MR #9 · asked for review"],
    ["Approved", "The reviewers approved · auto-merge set"],
    ["Merged", "MR #9 merged by auto-merge"],
    ["Closed", "Ticket done · issue #4 closed"],
  ]);
  const times = list.map((s) => s.at);
  expect(times.every((t) => t !== null)).toBe(true);
  expect([...times].sort()).toEqual(times);
  const review = list[3] as Extract<Step, { kind: "feedback" }>;
  expect(review.comments).toBe("1. use casefold\n2. add a test");
});

test("a move back to review that pushed nothing says what the engine found, not a pushed fix", () => {
  const { d, runs } = story();
  const why = "MR !9: the pipeline passed on ae31864f, nothing left to fix: back to review";
  const moves = d.moves.map((m) =>
    m.from_status === "verified" && m.at === at(40) ? { ...m, from_status: "planned", reason: why } : m,
  );
  const list = steps({ ...d, moves }, turns(runs, moves, []));
  const back = list.find((s) => s.title === "Back to review");
  expect(back?.headline).toMatch(/^The pipeline passed on ae31864f, nothing left to fix/);
  expect(list.filter((s) => s.title === "MR updated")).toHaveLength(1);
});
