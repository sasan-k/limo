import type { Board, TicketDetail, TicketDocs } from "@/api/types";

const STATUSES = ["todo", "planned", "built", "verified", "review", "done", "blocked", "abandoned"];

export function board(tkt1Status: string): Board {
  return {
    project: "shop",
    statuses: STATUSES,
    requirements: ["RQ-1"],
    queued: [],
    revisions: [],
    tickets: [
      {
        id: "TKT-1",
        title: "Cart shows a total",
        requirement: "RQ-1",
        status: tkt1Status,
        scope: ["api"],
        scenarios: ["SC-1"],
        depends_on: [],
        build_tries: 0,
        plan_tries: 0,
        part_of: "",
      },
      {
        id: "TKT-2",
        title: "Cart total includes tax",
        requirement: "RQ-2",
        status: "todo",
        scope: ["api"],
        scenarios: ["SC-2"],
        depends_on: ["TKT-1"],
        build_tries: 0,
        plan_tries: 0,
        part_of: "",
      },
    ],
  };
}

export function detail(): TicketDetail {
  return {
    ticket: board("planned").tickets[0]!,
    spec: "**Requirement:** RQ-1 — Cart\n\n## Requirements\n- **REQ-1** [F] total",
    scenarios: [{ id: "SC-1", text: "@SC-1 @REQ-1\nScenario: Cart shows a total\n  Given a cart" }],
    plan: "# TKT-1\n\n## Steps\n1. add total()",
    moves: [],
    shared_runs: [],
    other_spend: [],
    merge_log: [],
    resolver_watch: "",
    started: false,
    replan: false,
    waiting_on: [],
    review_rounds: 0,
    review_round_limit: 5,
    runs: [
      {
        id: "run-1",
        project: "shop",
        agent: "plan",
        requirement: null,
        ticket: "TKT-1",
        status: "succeeded",
        model: "claude-opus-5-5",
        output: "plan written",
        error: null,
        created_at: "2026-11-26T14:05:00+00:00",
        finished_at: "2026-11-26T14:09:00+00:00",
        cost: "0.400000",
        attempt: 1,
      },
    ],
  };
}

export function docs(): TicketDocs {
  const { spec, scenarios, plan } = detail();
  return { spec, scenarios, plan };
}
