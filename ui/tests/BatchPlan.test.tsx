import { screen, fireEvent, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Board, BoardTicket } from "@/api/types";

import { renderApp, serveApi } from "./harness";

function ticket(id: string, status = "todo"): BoardTicket {
  return {
    id,
    title: `Ticket ${id}`,
    requirement: "RQ-1",
    status,
    scope: ["api"],
    scenarios: [],
    depends_on: [],
    build_tries: 0,
    plan_tries: 0,
    part_of: "",
  };
}

const BOARD: Board = {
  project: "shop",
  statuses: ["todo", "planned"],
  requirements: ["RQ-1"],
  tickets: [ticket("TKT-1"), ticket("TKT-2"), ticket("TKT-3")],
  queued: ["TKT-1", "TKT-2"],
  revisions: [],
};

beforeEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

test("Plan on the planning column plans its queued tickets in one run", async () => {
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": BOARD,
      "POST /api/projects/shop/plan": { status: 202, body: { id: "r1", agent: "plan" } },
    },
  });
  renderApp("Board");
  await screen.findByTestId("ticket-TKT-1");
  const planning = screen.getByRole("region", { name: "planning" });
  fireEvent.click(within(planning).getByRole("button", { name: "Plan 2" }));
  await vi.waitFor(() =>
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/projects/shop/plan")).toBe(true),
  );
});

test("While the batch waits for a slot the button says so and its tickets wait to plan", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": {
        ...BOARD,
        batch: { run_id: "r1", status: "queued", tickets: ["TKT-1", "TKT-2"] },
      },
    },
  });
  renderApp("Board");
  await screen.findByTestId("ticket-TKT-1");
  const planning = screen.getByRole("region", { name: "planning" });
  expect(within(planning).getByRole("button", { name: "Planning 2…" })).toBeDisabled();
  expect(within(planning).getByText("Waiting for a free agent slot.")).toBeInTheDocument();
  expect(within(planning).getAllByText("waiting to plan")).toHaveLength(2);
});

test("Plan is off when nothing waits in the planning column", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": { ...BOARD, queued: [] },
    },
  });
  renderApp("Board");
  await screen.findByTestId("ticket-TKT-1");
  const planning = screen.getByRole("region", { name: "planning" });
  expect(within(planning).getByRole("button", { name: "Plan 0" })).toBeDisabled();
});

test("Planned tickets wait in planning, saying what they wait for", async () => {
  const waiting = { ...ticket("TKT-2", "planned"), depends_on: ["TKT-1"] };
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": {
        ...BOARD,
        tickets: [ticket("TKT-1", "review"), waiting, ticket("TKT-3", "planned")],
        queued: [],
      },
    },
  });
  renderApp("Board");
  await screen.findByTestId("ticket-TKT-1");
  const planning = screen.getByRole("region", { name: "planning" });
  expect(within(planning).getByText("planned · waiting for TKT-1")).toBeInTheDocument();
  expect(within(planning).getByText("planned · waiting for a run slot")).toBeInTheDocument();
});

test("Two builds at once both show in building, not only the agent's latest", async () => {
  const run = (id: string, ticket: string) => ({
    id,
    project: "shop",
    agent: "build",
    requirement: null,
    ticket,
    status: "running",
    attempt: 1,
    started_at: "2026-12-08T10:00:00+00:00",
    finished_at: null,
    result: "running",
    outcome: "running",
    cost: "$0.00",
  });
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": {
        ...BOARD,
        tickets: [ticket("TKT-1", "planned"), ticket("TKT-2", "planned")],
        queued: [],
      },
      "/api/agent-runs?limit=100": [run("r2", "TKT-2"), run("r1", "TKT-1")],
    },
  });
  renderApp("Board");
  await screen.findByTestId("ticket-TKT-1");
  const building = screen.getByRole("region", { name: "building" });
  expect(await within(building).findAllByText("building…")).toHaveLength(2);
  expect(
    within(screen.getByRole("region", { name: "planning" })).queryByText(/waiting for a run slot/),
  ).toBeNull();
});
