import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Board, TicketDetail } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { pickAction, renderApp, serveApi } from "./harness";

const PLAN = "/api/projects/shop/tickets/TKT-1/plan";
const WAIT = "Plans again after TKT-9 (limit: 1 under way); Re-plan now skips the wait";

beforeEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

function serve() {
  const sentBack: Board = { ...board("todo"), queued: ["TKT-1", "TKT-2"], revisions: ["TKT-1"] };
  const d: TicketDetail = { ...detail(), ticket: sentBack.tickets[0]!, replan: true };
  return serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": sentBack,
      "/api/projects/shop/board/TKT-1": d,
      [PLAN]: { text: WAIT },
      [`POST ${PLAN}`]: { status: 200, body: { run: null, reason: "run_active" } },
    },
  });
}

test("Plan counts only tickets with no plan and says the others are planned again by themselves", async () => {
  serve();
  renderApp("Board");
  await screen.findByTestId("ticket-TKT-1");
  const planning = within(screen.getByRole("region", { name: "planning" }));
  expect(planning.getByRole("button", { name: "Plan 1" })).toBeEnabled();
  expect(planning.getByText(/^1 to re-plan: starts by itself/)).toBeInTheDocument();
});

test("a ticket sent back to Plan says what it waits for and Re-plan now starts it", async () => {
  const calls = serve();
  renderApp("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  expect(await panel.findByText(WAIT)).toBeInTheDocument();
  await pickAction(panel, /^Re-plan now/);
  expect(await panel.findByText("Plans again once an agent slot frees.")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST" && c.path === PLAN)).toBe(true);
});
