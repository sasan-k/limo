import { expect, test } from "vitest";

import type { ResolverAudit, Run } from "@/api/types";
import { lead, turns } from "@/lib/turns";

const base: Run = {
  id: "x",
  project: "shop",
  agent: "plan",
  requirement: null,
  ticket: "TKT-1",
  status: "succeeded",
  model: "m",
  output: null,
  error: null,
  created_at: "2026-12-01T10:00:00+00:00",
  finished_at: "2026-12-01T10:02:00+00:00",
  cost: "0.100000",
  attempt: 1,
};

const run = (id: string, minute: number, over: Partial<Run>): Run => ({
  ...base,
  id,
  created_at: `2026-12-01T10:${String(minute).padStart(2, "0")}:00+00:00`,
  finished_at: `2026-12-01T10:${String(minute + 1).padStart(2, "0")}:30+00:00`,
  ...over,
});

/** Plan, a build that stopped, the resolver retrying it after a reply, the build again. */
function story(): { runs: Run[]; audit: ResolverAudit } {
  const runs = [
    run("b2", 40, { agent: "build", ticket_status: "planned", end_status: "built" }),
    run("r1", 30, {
      agent: "resolver",
      output: '## Diagnosis\n\n```json\n{"type": "retry", "stage": "build"}\n```',
    }),
    run("b1", 20, {
      agent: "build",
      ticket_status: "planned",
      end_status: "planned",
      output: "## Build\n\nThe build stopped at STEP-2.\n\n- a",
    }),
    run("p1", 10, { agent: "plan", ticket_status: "todo", end_status: "planned" }),
  ];
  const audit = {
    resolver_run: { id: "r1" },
    why: "The build did not move on",
    sent_by: "human",
    reply: "continue",
    outcome: "applied",
  } as unknown as ResolverAudit;
  return { runs, audit };
}

test("each turn says why it ran and how it ended, in order", () => {
  const { runs, audit } = story();
  const t = turns(runs, [], [audit]);
  expect(t.map((x) => x.title)).toEqual(["Plan 1", "Build 1", "Resolver", "Build 2"]);
  expect(t[0]).toMatchObject({
    why: "The ticket was picked up from To do",
    outcome: { text: "Moved on" },
    change: { from: "todo", to: "planned" },
  });
  expect(t[1]).toMatchObject({
    why: "The plan was ready",
    outcome: { text: "Stopped without moving on", tone: "warning" },
    summary: "The build stopped at STEP-2.",
  });
  expect(t[2]).toMatchObject({
    why: "The build did not move on",
    quote: "continue",
    outcome: { text: "Retried build" },
  });
  expect(t[3]!.why).toBe("The resolver: retried build after your reply");
  expect(t[3]!.seconds).toBe(90);
});

test("a failed run, a review fix pass and a retry after a failure", () => {
  const runs = [
    run("b3", 50, {
      agent: "build",
      args: "review=2",
      note: "rename total()",
      ticket_status: "built",
      end_status: "built",
    }),
    run("b2", 40, { agent: "build", ticket_status: "planned", end_status: "built" }),
    run("b1", 20, { agent: "build", status: "failed", error: "boom", ticket_status: "planned" }),
  ];
  const t = turns(runs, [], []);
  expect(t[0]!.outcome).toEqual({ tone: "danger", text: "Failed" });
  expect(t[1]!.why).toBe("Another try: Build 1 ended “failed”");
  expect(t[2]).toMatchObject({
    title: "Build 3",
    why: "Fix the comments from review round 2",
    quote: "rename total()",
  });
});

test("lead skips headings, bold labels and lists", () => {
  expect(lead("# Title\n\n**Why**\n\n- x\n\nIt worked.\n\nMore.")).toBe("It worked.");
  expect(lead(null)).toBeNull();
});

test("review fix passes are builds, counted with them", () => {
  const fix = (id: string, minute: number, round: number): Run =>
    run(id, minute, { agent: "build", args: `review=${round}`, ticket_status: "planned" });
  const runs = [fix("f3", 50, 4), fix("f2", 40, 1), fix("f1", 30, 1)];
  expect(turns(runs, [], []).map((t) => t.title)).toEqual(["Build 1", "Build 2", "Build 3"]);
});

test("a resolver run that read new MR feedback is a Triage, and says the model it picked", () => {
  const triage = run("r2", 30, {
    agent: "resolver",
    args: "incident=2 feedback",
    output:
      '```json\n{"type": "retry", "stage": "build", "note": "Return 0", "model": "claude-opus-5-5"}\n```',
  });
  const t = turns([triage], [], []);
  expect(t[0]!.title).toBe("Triage");
  expect(t[0]!.outcome).toEqual({ tone: "success", text: "Retried build on Opus 5.5" });
});

test("a reply on the MR and a pipeline run again read in words", () => {
  const reply = run("r3", 30, {
    agent: "resolver",
    args: "incident=3 feedback",
    output: '```json\n{"type": "reply", "body": "Prices are in cents."}\n```',
  });
  const rerun = run("r4", 40, { agent: "resolver", output: '```json\n{"type": "rerun-ci"}\n```' });
  const t = turns([rerun, reply], [], []);
  expect(t.map((x) => [x.title, x.outcome.text])).toEqual([
    ["Triage", "Answered on the MR"],
    ["Resolver", "Ran the failed jobs again"],
  ]);
});
