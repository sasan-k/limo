import { act, fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { InboxItem } from "@/api/types";

import { board, detail, docs } from "./boardFixtures";
import { card, FakeEventSource, openFolds, renderApp, serveApi } from "./harness";

const ESCALATION: InboxItem = {
  id: "inc-1",
  project: "shop",
  ticket: "TKT-1",
  kind: "escalation",
  reason: "Should totals include tax?",
  created_at: "2026-11-26T14:05:00+00:00",
  choices: [],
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
  await screen.findByRole("region", { name: "in review" });
  expect(column("in review").getByText("TKT-1")).toBeInTheDocument();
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

test("FT-13.12 clicking a ticket opens its scenarios, plan and runs; Close dismisses it", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-1": detail(),
      "/api/projects/shop/board/TKT-1/docs": docs(),
    },
  });
  await open("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  expect(await panel.findByRole("heading", { name: "Cart shows a total" })).toBeInTheDocument();
  expect(panel.getAllByText("TKT-1")[0]).toBeInTheDocument();
  await openFolds(panel, "Scenarios", "Spec", "Plan", "Runs");
  const scenarios = panel.getByRole("region", { name: "scenarios" });
  expect(await within(scenarios).findByText("Scenario:")).toHaveAttribute("data-kind", "keyword");
  expect(scenarios).toHaveTextContent("Scenario: Cart shows a total");
  expect(panel.getByRole("region", { name: "spec" })).toHaveTextContent("REQ-1 [F] total");
  expect(panel.getByRole("region", { name: "plan" })).toHaveTextContent("1. add total()");
  expect(within(panel.getByRole("region", { name: "runs" })).getByText("plan")).toBeInTheDocument();
  expect(within(panel.getByRole("region", { name: "runs" })).getByText("$0.40")).toBeInTheDocument();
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
        runs: [],
      },
      "/api/projects/shop/board/TKT-2/docs": { ...docs(), plan: null },
    },
  });
  await open("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-2"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-2" }));
  await openFolds(panel, "Plan", "Runs");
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
  routes.current["/api/projects/shop/board"] = board("built");
  act(() => FakeEventSource.last?.emit("run.finished"));
  await vi.waitFor(() => expect(column("verifying").getByText("TKT-1")).toBeInTheDocument());
});

test("FT-13.10 board without projects says so", async () => {
  serveApi({ current: { "/api/projects": [] } });
  await open("Board");
  expect(await screen.findByText("No projects yet. Add one in Settings.")).toBeInTheDocument();
});

test("FT-30.11 a ticket shows the repo its plan picked and the ticket it is a part of", async () => {
  const data = board("planned");
  data.tickets[1] = { ...data.tickets[1]!, repo: "web", part_of: "TKT-1" };
  serveApi({ current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/board": data } });
  await open("Board");
  const card = within(await screen.findByTestId("ticket-TKT-2"));
  expect(card.getByText("web")).toHaveAttribute("data-field", "repo");
  expect(card.getByText("part of TKT-1")).toBeInTheDocument();
  expect(within(screen.getByTestId("ticket-TKT-1")).queryByText("part of", { exact: false })).toBeNull();
});

test("a review to-do shows its repo and MR link; Done needs no response", async () => {
  const todo: InboxItem = {
    id: "t1",
    project: "shop",
    kind: "todo",
    repo: "authz",
    subject: "architecture",
    reason: "Decide whether the Keto docs stay",
    created_at: "2026-12-06T14:05:00+00:00",
    choices: [],
    link: "https://git.example/mr/3",
  };
  const routes = {
    current: {
      "/api/inbox": [todo],
      "POST /api/inbox/t1/continue": { status: 200, body: { run: null, reason: "done" } },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-t1"));
  expect(entry.getByText("architecture · authz")).toBeInTheDocument();
  expect(entry.getByRole("link", { name: "Open MR" })).toHaveAttribute("href", todo.link);
  expect(entry.queryByLabelText("Response")).toBeNull();
  routes.current["/api/inbox"] = [];
  fireEvent.click(entry.getByRole("button", { name: "Done" }));
  expect(await screen.findByText("Nothing waiting for you.")).toBeInTheDocument();
  expect(calls.find((c) => c.method === "POST")?.path).toBe("/api/inbox/t1/continue");
});

test("Retry build on an escalation runs the failed stage again without the resolver", async () => {
  const routes = {
    current: {
      "/api/inbox": [
        {
          ...ESCALATION,
          stage: "build",
          choices: ["build"],
          detail: "- build run failed: model not supported",
        },
      ],
      "POST /api/inbox/inc-1/retry": { status: 200, body: { run: null, reason: "started" } },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-TKT-1"));
  expect(entry.getByText("- build run failed: model not supported")).toBeInTheDocument();
  routes.current["/api/inbox"] = [];
  fireEvent.click(entry.getByRole("button", { name: "Retry build" }));
  expect(await screen.findByText("Nothing waiting for you.")).toBeInTheDocument();
  expect(calls.find((c) => c.method === "POST")?.path).toBe("/api/inbox/inc-1/retry");
});

test("A ticket verify sent back offers Re-plan, Retry build, Accept as is and a reply", async () => {
  const routes = {
    current: {
      "/api/inbox": [
        {
          ...ESCALATION,
          reason: "Re-plan TKT-1, retry its build, or accept it as is?",
          choices: ["plan", "build", "close"],
        },
      ],
      "POST /api/inbox/inc-1/retry": { status: 200, body: { run: null, reason: "started" } },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-TKT-1"));
  expect(entry.getByRole("button", { name: "Re-plan" })).toBeInTheDocument();
  expect(entry.getByRole("button", { name: "Retry build" })).toBeInTheDocument();
  expect(entry.getByLabelText("Response")).toBeInTheDocument(); // a custom reply goes to the resolver
  routes.current["/api/inbox"] = [];
  fireEvent.click(entry.getByRole("button", { name: "Accept as is" }));
  expect(await screen.findByText("Nothing waiting for you.")).toBeInTheDocument();
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({ stage: "close" });
});
