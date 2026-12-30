import { act, fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { CostTotals } from "@/api/types";

import { FakeEventSource, renderApp, serveApi } from "./harness";

const SHOP: CostTotals = {
  per_agent: { build: "0.500000", plan: "3.000000", spec: "0.250000" },
  per_ticket: { "TKT-1": "1.500000", none: "0.250000", "TKT-4": "2.000000" },
  per_agent_ticket: [
    { agent: "build", ticket: "TKT-1", requirement: "RQ-1", cost: "0.500000" },
    { agent: "plan", ticket: "TKT-1", requirement: "RQ-1", cost: "1.000000" },
    { agent: "spec", ticket: "none", requirement: "RQ-2", cost: "0.250000" },
    { agent: "plan", ticket: "TKT-4", requirement: "RQ-2", cost: "2.000000" },
  ],
  per_requirement: [
    { requirement: "RQ-1", title: "Cart", status: "done", tickets: ["TKT-1"], cost: "1.500000" },
    { requirement: "RQ-2", title: "Tax", status: "ticketed", tickets: ["TKT-4"], cost: "2.250000" },
  ],
  overall: "3.750000",
};

const EMPTY: CostTotals = {
  per_agent: {},
  per_ticket: {},
  per_agent_ticket: [],
  per_requirement: [],
  overall: "0.000000",
};

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

function row(table: string, label: string): string {
  const header = within(screen.getByRole("region", { name: table })).getByRole("rowheader", { name: label });
  return header.closest("tr")?.querySelector("td")?.textContent ?? "";
}

async function openCost(): Promise<void> {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Cost" }));
  await screen.findByTestId("cost-overall");
}

test("FT-15.1 cost view shows the four totals of the project", async () => {
  serveApi({ current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/costs": SHOP } });
  await openCost();
  expect(row("Per agent", "plan")).toBe("$3.00");
  expect(row("Per agent", "build")).toBe("$0.50");
  expect(row("Per ticket", "TKT-1")).toBe("$1.50");
  expect(row("Per agent on ticket", "build on TKT-1")).toBe("$0.50");
  expect(screen.getByTestId("cost-overall")).toHaveTextContent("$3.75");
});

test("FT-15.2 cost.updated event refetches the totals without reload", async () => {
  const routes = {
    current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/costs": EMPTY } as Record<
      string,
      unknown
    >,
  };
  serveApi(routes);
  await openCost();
  expect(
    within(screen.getByRole("region", { name: "Per agent" })).getByText("No cost yet."),
  ).toBeInTheDocument();
  routes.current["/api/projects/shop/costs"] = SHOP;
  act(() => FakeEventSource.last?.emit("cost.updated"));
  await vi.waitFor(() => expect(screen.getByTestId("cost-overall")).toHaveTextContent("$3.75"));
});

test("FT-15.3 switching project loads that project's totals", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }, { name: "blog" }],
      "/api/projects/shop/costs": SHOP,
      "/api/projects/blog/costs": EMPTY,
    },
  });
  await openCost();
  fireEvent.change(screen.getByLabelText("Project"), { target: { value: "blog" } });
  await vi.waitFor(() => expect(screen.getByTestId("cost-overall")).toHaveTextContent("$0.00"));
});

test("FT-15.4 unknown project shows the engine's message", async () => {
  serveApi({ current: { "/api/projects": [{ name: "gone" }] } });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Cost" }));
  expect(await screen.findByText("GET /api/projects/gone/costs failed: 404")).toBeInTheDocument();
});

function requirementRow(rq: string): HTMLElement {
  const table = within(screen.getByRole("region", { name: "By requirement" }));
  return table.getByText(rq).closest("tr") as HTMLElement;
}

test("each requirement document shows its status, tickets and total cost", async () => {
  serveApi({ current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/costs": SHOP } });
  await openCost();
  const rq1 = within(requirementRow("RQ-1"));
  expect(rq1.getByText("done")).toBeInTheDocument();
  expect(rq1.getByText("$1.50")).toBeInTheDocument();
  expect(within(requirementRow("RQ-2")).getByText("$2.25")).toBeInTheDocument();
});

test("filtering by requirement narrows every total to its spec runs and tickets", async () => {
  serveApi({ current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/costs": SHOP } });
  await openCost();
  fireEvent.change(screen.getByLabelText("Requirement"), { target: { value: "RQ-2" } });
  expect(screen.getByTestId("cost-overall")).toHaveTextContent("$2.25");
  expect(screen.getByTestId("cost-scope")).toHaveTextContent("ticketed · 1 ticket");
  expect(row("Per agent", "spec")).toBe("$0.25");
  expect(row("Per agent", "plan")).toBe("$2.00");
  expect(row("Per ticket", "no ticket")).toBe("$0.25");
  expect(within(screen.getByRole("region", { name: "Per agent" })).queryByText("build")).toBeNull();
  fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "plan" } });
  expect(screen.getByTestId("cost-overall")).toHaveTextContent("$2.00");
  fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(screen.getByTestId("cost-overall")).toHaveTextContent("$3.75");
});

test("clicking a requirement row filters to it; clicking again clears", async () => {
  serveApi({ current: { "/api/projects": [{ name: "shop" }], "/api/projects/shop/costs": SHOP } });
  await openCost();
  fireEvent.click(within(requirementRow("RQ-1")).getByRole("button"));
  expect(screen.getByTestId("cost-overall")).toHaveTextContent("$1.50");
  expect(screen.getByLabelText("Requirement")).toHaveValue("RQ-1");
  fireEvent.click(within(requirementRow("RQ-1")).getByRole("button"));
  expect(screen.getByTestId("cost-overall")).toHaveTextContent("$3.75");
});

test("the cost page shows the total of all projects and this month's part", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/costs": SHOP,
      "/api/costs/total": { overall: "120.500000", month: "12.250000" },
    },
  });
  await openCost();
  await vi.waitFor(() => expect(screen.getByTestId("cost-all-projects")).toHaveTextContent("$120.50"));
  expect(screen.getByTestId("cost-month")).toHaveTextContent("$12.25 this month");
});
