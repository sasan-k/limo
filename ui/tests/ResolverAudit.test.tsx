import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { ResolverAudit, TicketDetail } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi } from "./harness";

const ENTRY: ResolverAudit = {
  id: "i1",
  ticket: "TKT-1",
  k: 2,
  opened_at: "2026-12-06T15:00:00+00:00",
  trigger: "no-transition",
  why: "The build run finished but did not move the ticket on (it stayed planned)",
  sent_by: "runner",
  sent_by_text: "Limo's runner: it saw the ticket stuck while stepping the board",
  reply: null,
  ticket_status: "planned",
  stage_run: { id: "b1", agent: "build", status: "succeeded", model: "m", args: "review=1" },
  resolver_run: { id: "r1", agent: "resolver", status: "succeeded", model: "m", cost: "0.42" },
  diagnosis: "plan-detail",
  confidence: "high",
  reasoning: "The fix pass stopped: the plan names no route for /cart.",
  action: '{"fix": "add the route", "type": "replan"}',
  outcome: "suggested",
  outcome_text: "Suggested to re-plan: add the route; waiting for you (Re-plan or Retry build)",
  ask: "Re-plan TKT-1 as suggested, or retry its build?",
  detail: null,
  moves: [],
  bundle: "work/incidents/TKT-1-2.md",
  report: "work/reports/TKT-1-resolve-2.md",
};

const APPLIED: ResolverAudit = {
  ...ENTRY,
  id: "i0",
  ticket: "TKT-3",
  k: 1,
  outcome: "applied",
  outcome_text: "Applied: retry build",
  moves: [
    {
      at: "2026-12-06T14:00:00+00:00",
      from_status: "blocked",
      to_status: "planned",
      reason: "Resolver: retry build",
    },
  ],
};

/** Plan, a build that stopped, the resolver (run r1) and the re-plan it asked for. */
function withResolver(): TicketDetail {
  const d = detail();
  const plan = d.runs[0]!;
  const at = (m: number) => `2026-11-26T15:${String(m).padStart(2, "0")}:00+00:00`;
  return {
    ...d,
    runs: [
      {
        ...plan,
        id: "p2",
        attempt: 2,
        ticket_status: "planned",
        end_status: "planned",
        created_at: at(30),
        note: "add the route",
      },
      { ...plan, id: "r1", agent: "resolver", output: null, created_at: at(20), args: "incident=2" },
      {
        ...plan,
        id: "b1",
        agent: "build",
        ticket_status: "planned",
        end_status: "planned",
        created_at: at(10),
      },
      { ...plan, ticket_status: "todo", end_status: "planned" },
    ],
  };
}

beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

test("the Resolver page shows why, who sent it, what the resolver did and the result", async () => {
  serveApi({
    current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/resolver-audit": [ENTRY, APPLIED] },
  });
  renderApp("Resolver");
  const entry = within(await screen.findByRole("article", { name: "TKT-1 incident 2" }));
  expect(entry.getByText(ENTRY.why)).toBeInTheDocument();
  expect(entry.getByText(/build run · \(review=1\)/)).toBeInTheDocument();
  expect(entry.getByText(ENTRY.sent_by_text)).toBeInTheDocument();
  expect(entry.getByText(ENTRY.reasoning!)).toBeInTheDocument();
  expect(entry.getByText("plan-detail")).toBeInTheDocument();
  expect(entry.getByText(ENTRY.outcome_text)).toBeInTheDocument();
  expect(entry.getByText("suggested, waiting for you")).toBeInTheDocument();
  const applied = within(screen.getByRole("article", { name: "TKT-3 incident 1" }));
  expect(applied.getByText("blocked → planned")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Filter by ticket"), { target: { value: "tkt-3" } });
  expect(screen.queryByRole("article", { name: "TKT-1 incident 2" })).toBeNull();
});

test("a resolver turn says why it ran and what it chose; the build after it says the resolver sent it", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-1": withResolver(),
      "/api/projects/shop/resolver-audit?ticket=TKT-1": [{ ...ENTRY, outcome: "applied" }],
    },
  });
  renderApp("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  const turns = within(await panel.findByRole("region", { name: "turns" }));
  // in order: Plan 1, Build 1, Resolver, Plan 2 (shown)
  const open = within(turns.getByTestId("turn-detail"));
  expect(await open.findByText("The resolver asked for a new plan")).toBeInTheDocument();
  expect(open.getByText("add the route")).toBeInTheDocument();
  fireEvent.click(turns.getByRole("button", { name: /^Resolver/ }));
  expect(await turns.findByText(ENTRY.why)).toBeInTheDocument();
  expect(turns.getAllByText("Asked for a new plan").length).toBeGreaterThan(0);
});

test("a triage card says who decided and whether the feedback came back", async () => {
  const triage: ResolverAudit = {
    ...ENTRY,
    id: "i5",
    k: 5,
    trigger: "feedback",
    outcome: "applied",
    outcome_text: "Applied: retry build (the triage judge)",
    decided_by: "triage",
    came_back: false,
  };
  const rule: ResolverAudit = { ...triage, id: "i4", k: 4, decided_by: "rule", came_back: true };
  serveApi({
    current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/resolver-audit": [triage, rule] },
  });
  renderApp("Resolver");
  const held = within(await screen.findByRole("article", { name: "TKT-1 incident 5" }));
  expect(held.getByText("decided by triage · held")).toBeInTheDocument();
  const back = within(screen.getByRole("article", { name: "TKT-1 incident 4" }));
  expect(back.getByText("decided by a rule (no model) · feedback came back")).toBeInTheDocument();
});
