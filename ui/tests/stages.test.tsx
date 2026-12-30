import { expect, test } from "vitest";

import { boardStages, stageOf } from "@/lib/stages";

import { board } from "./boardFixtures";

const ticket = (status: string) => ({ ...board(status).tickets[0]! });

test("a ticket shows in the stage it is in now: each finished stage moves it to the next one", () => {
  expect(stageOf(ticket("todo"), false)).toBe("todo");
  expect(stageOf(ticket("todo"), true)).toBe("planning");
  expect(stageOf(ticket("planned"), false)).toBe("planning"); // planned, build not started: waits its turn
  expect(stageOf(ticket("planned"), false, true)).toBe("building");
  expect(stageOf({ ...ticket("planned"), build_tries: 1 }, false)).toBe("building");
  expect(stageOf(ticket("built"), false)).toBe("verifying");
  expect(stageOf(ticket("verified"), false)).toBe("closing");
  expect(stageOf(ticket("review"), false)).toBe("review");
  expect(stageOf(ticket("done"), false)).toBe("done");
  expect(stageOf(ticket("awaiting_approval"), false)).toBe("awaiting_approval");
});

test("columns are the stages in order; an unmapped status gets its own column before done", () => {
  const labels = boardStages([
    "todo",
    "planned",
    "built",
    "verified",
    "review",
    "done",
    "awaiting_approval",
  ]).map((s) => s.label);
  expect(labels).toEqual([
    "todo",
    "planning",
    "building",
    "verifying",
    "closing",
    "QA & docs",
    "in review",
    "awaiting approval",
    "done",
    "blocked",
    "abandoned",
  ]);
});
