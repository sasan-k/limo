import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi } from "./harness";

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

async function open(page: string): Promise<void> {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: page }));
}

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

function serveSpend(): void {
  const run = detail().runs[0]!;
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("built"),
      "/api/projects/shop/board/TKT-1": {
        ...detail(),
        runs: [
          {
            ...run,
            id: "run-3",
            agent: "build",
            cost: "1.250000",
            tokens: { input: 1000, output: 2000, cache_read: 40000, cache_write: 7000 },
            tool_calls: 30,
          },
          { ...run, id: "run-2", agent: "build", cost: "0.500000" },
          run,
        ],
      },
    },
  });
}

test("ticket details sum cost, tokens and tool calls of its runs per agent, with totals", async () => {
  serveSpend();
  await open("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  const plan = within(await panel.findByTestId("cost-plan"));
  expect(plan.getByText("1 run")).toBeInTheDocument();
  expect(plan.getByText("$0.40")).toBeInTheDocument();
  const build = within(panel.getByTestId("cost-build"));
  expect(build.getByText("2 runs")).toBeInTheDocument();
  expect(build.getByText("$1.75")).toBeInTheDocument();
  expect(within(panel.getByTestId("cost-total")).getByText("$2.15")).toBeInTheDocument();
  expect(within(panel.getByTestId("tokens-total")).getByText("50,000 tokens")).toBeInTheDocument();
  expect(build.getByText("50k tok")).toBeInTheDocument();
  expect(build.getByText("30 calls")).toBeInTheDocument();
  expect(within(panel.getByTestId("tools-total")).getByText("30")).toBeInTheDocument();
  const kinds = within(panel.getByRole("list", { name: "tokens by kind" }));
  expect(kinds.getByText("cache read").nextSibling).toHaveTextContent("40k");
  expect(panel.getByTestId("ticket-cost")).toHaveTextContent("$2.15");
  expect(panel.getByTestId("ticket-tokens")).toHaveTextContent("50k");
  // the newest turn starts open with its numbers
  expect(within(panel.getByTestId("turn-detail")).getByText("30 tool calls")).toBeInTheDocument();
});

test("a batch plan shows as the ticket's Plan step, its cost kept out of the ticket's", async () => {
  const run = detail().runs[0]!;
  const build = {
    ...run,
    id: "b1",
    agent: "build",
    cost: "0.500000",
    created_at: "2026-12-12T10:00:00+00:00",
  };
  const batch = {
    ...run,
    id: "p1",
    ticket: null,
    args: "batch",
    note: "TKT-1 TKT-2",
    cost: "3.000000",
    created_at: "2026-12-12T09:00:00+00:00",
  };
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("built"),
      "/api/projects/shop/board/TKT-1": { ...detail(), runs: [build], shared_runs: [batch] },
    },
  });
  await open("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  expect(await panel.findByTestId("ticket-cost")).toHaveTextContent("$0.50");
  const flow = within(panel.getByRole("list", { name: "steps in order" }));
  fireEvent.click(flow.getByRole("button", { name: /^Plan 1/ }));
  expect(panel.getByText("Planned in one batch with other tickets")).toBeInTheDocument();
  expect(panel.getByText(/shared by 2 tickets: not in this ticket's cost/)).toBeInTheDocument();
});
