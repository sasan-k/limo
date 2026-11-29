import { act, fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Board, InboxItem, TicketDetail } from "@/api/types";

import { card, FakeEventSource, renderApp, serveApi } from "./harness";

const STATUSES = ["todo", "planned", "built", "verified", "review", "done", "blocked", "abandoned"];

function board(tkt1Status: string): Board {
  return {
    project: "shop",
    statuses: STATUSES,
    queued: [],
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
      },
    ],
  };
}

const ESCALATION: InboxItem = {
  id: "inc-1",
  project: "shop",
  ticket: "TKT-1",
  kind: "escalation",
  reason: "Should totals include tax?",
  created_at: "2026-11-26T14:05:00+00:00",
  link: "https://github.com/acme/shop/issues/7",
};

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

function column(status: string) {
  return within(screen.getByRole("region", { name: status }));
}

async function open(page: string): Promise<void> {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: page }));
}

test("FT-13.5 one board puts tickets of every requirement in their status column", async () => {
  serveApi({ current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/board": board("review") } });
  await open("Board");
  await screen.findByRole("region", { name: "review" });
  expect(column("review").getByText("TKT-1")).toBeInTheDocument();
  expect(column("todo").getByText("TKT-2")).toBeInTheDocument();
  expect(within(screen.getByTestId("ticket-TKT-2")).getByText("RQ-2")).toBeInTheDocument();
  expect(within(screen.getByTestId("ticket-TKT-2")).getByText("depends on TKT-1")).toBeInTheDocument();
  expect(within(screen.getByTestId("ticket-TKT-1")).queryByText(/depends on/)).toBeNull();
});

test("a ticket glows while an agent of its project works on it", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/agent-cards": [
        card({ state: "active", ticket: "TKT-1" }),
        card({ agent: "plan", ticket: "TKT-2" }),
      ],
    },
  });
  await open("Board");
  await vi.waitFor(() => expect(screen.getByTestId("ticket-TKT-1")).toHaveAttribute("data-active", "true"));
  expect(screen.getByTestId("ticket-TKT-1")).toHaveClass("glow-active");
  expect(screen.getByTestId("ticket-TKT-2")).not.toHaveAttribute("data-active");
});

test("FT-13.19 a ticket says what is happening to it now: agent working, agent stuck, waiting for you", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("built"),
      "/api/agent-cards": [card({ agent: "verify", state: "active", ticket: "TKT-1" })],
      "/api/inbox": [{ ...ESCALATION, ticket: "TKT-2" }],
    },
  });
  await open("Board");
  const tkt1 = within(await screen.findByTestId("ticket-TKT-1"));
  expect(await tkt1.findByText("verifying…")).toBeInTheDocument();
  expect(await within(screen.getByTestId("ticket-TKT-2")).findByText("waiting for you")).toBeInTheDocument();
});

test("a ticket shows what agents have spent on it so far; an unspent ticket shows no cost", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("built"),
      "/api/projects/shop/costs": {
        per_agent: {},
        per_ticket: { "TKT-1": "1.850000" },
        per_agent_ticket: [],
        per_requirement: [],
        overall: "1.850000",
      },
    },
  });
  await open("Board");
  expect(await within(await screen.findByTestId("ticket-TKT-1")).findByText("$1.85")).toBeInTheDocument();
  expect(within(screen.getByTestId("ticket-TKT-2")).queryByText(/\$/)).toBeNull();
});

test("a ticket whose agent is stuck says so and does not glow", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/agent-cards": [card({ state: "stuck", ticket: "TKT-1" })],
    },
  });
  await open("Board");
  expect(
    await within(await screen.findByTestId("ticket-TKT-1")).findByText("stuck building"),
  ).toBeInTheDocument();
  expect(screen.getByTestId("ticket-TKT-1")).not.toHaveClass("glow-active");
});

function detail(): TicketDetail {
  return {
    ticket: board("planned").tickets[0]!,
    scenarios: [{ id: "SC-1", text: "@SC-1 @REQ-1\nScenario: Cart shows a total\n  Given a cart" }],
    plan: "# TKT-1\n\n## Steps\n1. add total()",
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

test("FT-13.12 clicking a ticket opens its scenarios, plan and runs; Close dismisses it", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-1": detail(),
    },
  });
  await open("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  expect(await panel.findByRole("heading", { name: "Cart shows a total" })).toBeInTheDocument();
  expect(panel.getByText("TKT-1")).toBeInTheDocument();
  expect(panel.getByText(/Scenario: Cart shows a total/)).toBeInTheDocument();
  expect(panel.getByText(/1\. add total\(\)/)).toBeInTheDocument();
  expect(within(panel.getByRole("region", { name: "runs" })).getByText("plan")).toBeInTheDocument();
  expect(panel.getByText("$0.40")).toBeInTheDocument();
  fireEvent.click(panel.getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("FT-13.13 a ticket without plan or runs says so; Escape closes it", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-2": {
        ...detail(),
        ticket: board("planned").tickets[1]!,
        plan: null,
        runs: [],
      },
    },
  });
  await open("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-2"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-2" }));
  expect(await panel.findByText("Not planned yet.")).toBeInTheDocument();
  expect(panel.getByText("No runs yet.")).toBeInTheDocument();
  fireEvent.keyDown(window, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("FT-13.6 inbox lists an escalated ticket with its ask and issue link", async () => {
  serveApi({ current: { "/api/inbox": [ESCALATION] } });
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-TKT-1"));
  expect(entry.getByText("Should totals include tax?")).toBeInTheDocument();
  expect(entry.getByRole("link", { name: "Open issue" })).toHaveAttribute("href", ESCALATION.link);
});

test("FT-13.7 Continue sends the typed response and refetches the inbox", async () => {
  const routes = {
    current: {
      "/api/inbox": [ESCALATION],
      "POST /api/inbox/inc-1/continue": { status: 200, body: { run: null, reason: "resolving" } },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-TKT-1"));
  const button = entry.getByRole("button", { name: "Continue" });
  expect(button).toBeDisabled();
  fireEvent.change(entry.getByLabelText("Response"), { target: { value: "Yes, include tax" } });
  routes.current["/api/inbox"] = [];
  fireEvent.click(button);
  expect(await screen.findByText("Nothing waiting for you.")).toBeInTheDocument();
  const post = calls.find((c) => c.method === "POST");
  expect(post).toEqual({
    method: "POST",
    path: "/api/inbox/inc-1/continue",
    body: { response: "Yes, include tax" },
  });
});

test("FT-13.8 Continue shows the engine's error message", async () => {
  serveApi({
    current: {
      "/api/inbox": [{ ...ESCALATION, kind: "budget", reason: "ticket budget reached", link: null }],
      "POST /api/inbox/inc-1/continue": {
        status: 404,
        body: { error: { code: "hold_not_found", message: "item inc-1 not found" } },
      },
    },
  });
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-TKT-1"));
  expect(entry.queryByLabelText("Response")).toBeNull();
  fireEvent.click(entry.getByRole("button", { name: "Continue" }));
  expect(await entry.findByText("item inc-1 not found")).toBeInTheDocument();
});

test("FT-13.9 run.finished event refetches the board without reload", async () => {
  const routes = {
    current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/board": board("todo") } as Record<
      string,
      unknown
    >,
  };
  serveApi(routes);
  await open("Board");
  await screen.findByRole("region", { name: "todo" });
  await vi.waitFor(() => expect(column("todo").getByText("TKT-1")).toBeInTheDocument());
  routes.current["/api/projects/shop/board"] = board("planned");
  act(() => FakeEventSource.last?.emit("run.finished"));
  await vi.waitFor(() => expect(column("planned").getByText("TKT-1")).toBeInTheDocument());
});

test("FT-13.10 board without projects says so", async () => {
  serveApi({ current: { "/api/projects": [] } });
  await open("Board");
  expect(await screen.findByText("No projects yet.")).toBeInTheDocument();
});
