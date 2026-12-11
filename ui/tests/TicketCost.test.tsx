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
  expect(within(panel.getByTestId("tile-cost")).getByText("$2.15")).toBeInTheDocument();
  expect(within(panel.getByTestId("tile-tokens")).getByText("50k")).toBeInTheDocument();
  fireEvent.click(panel.getByRole("heading", { name: "Runs" }));
  expect(await panel.findByText("30 tool calls")).toHaveAttribute("data-field", "tool-calls");
});
