import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { TicketDetail } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { menuItem, openStep, pickAction, renderApp, serveApi } from "./harness";

beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

async function openTicket(d: TicketDetail, extra: Record<string, unknown> = {}) {
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-1": d,
      ...extra,
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  return { calls, panel: within(await screen.findByRole("dialog", { name: "ticket TKT-1" })) };
}

test("Start build on a planned ticket starts its build now", async () => {
  const { calls, panel } = await openTicket(detail(), {
    "POST /api/projects/shop/tickets/TKT-1/build": { status: 200, body: { run: null, reason: "run_active" } },
  });
  await pickAction(panel, /^Start build/);
  expect(await panel.findByText("Starts once a run slot frees.")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST" && c.path === "/api/projects/shop/tickets/TKT-1/build")).toBe(
    true,
  );
});

test("Start build waits for the tickets it depends on", async () => {
  const { panel } = await openTicket({ ...detail(), waiting_on: ["TKT-0"] });
  const item = await menuItem(panel, /^Start build/);
  expect(item).toBeDisabled();
  expect(item).toHaveTextContent("Waits for TKT-0");
});

test("a ticket started by a human says so instead of the button", async () => {
  const { panel } = await openTicket({ ...detail(), started: true });
  expect(await panel.findByText(/Started by you/)).toBeInTheDocument();
  expect(panel.queryByRole("button", { name: "Start build" })).toBeNull();
});

test("a ticket shows spec's plain-words brief of what it changes", async () => {
  const brief = "## What changes\nThe cart shows tax.\n\n## After it is done\n- 2 apples at $3 → tax $0.60\n";
  const { panel } = await openTicket({ ...detail(), brief });
  await openStep(panel, /^Ticketed/);
  const section = within(await panel.findByRole("region", { name: "what this ticket changes" }));
  expect(section.getByText(/2 apples at \$3/)).toBeInTheDocument();
});
