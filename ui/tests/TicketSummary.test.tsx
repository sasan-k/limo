import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { TicketSummary } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi } from "./harness";

const URL = "/api/projects/shop/board/TKT-1/summary";
const SUMMARY: TicketSummary = {
  ticket: "TKT-1",
  text: "- Build failed twice on a **type error**.\n- The resolver retried it and it passed.",
  model: "claude-haiku-5-5",
  cost: "0.004200",
  created_at: "2026-12-06T15:00:00+00:00",
};

beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

function open(latest: TicketSummary | null) {
  const routes: Record<string, unknown> = {
    "/api/projects": [{ name: "shop" }],
    "/api/projects/shop/board": board("todo"),
    "/api/projects/shop/board/TKT-1": detail(),
    [URL]: latest,
    [`POST ${URL}`]: { status: 200, body: SUMMARY },
  };
  const calls = serveApi({ current: routes });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  return calls;
}

async function openDetails() {
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
}

test("Summarize asks the engine and shows the bullets with model, cost and time", async () => {
  const calls = open(null);
  await openDetails();
  fireEvent.click(await screen.findByRole("button", { name: "Summarize" }));
  const section = within(await screen.findByRole("region", { name: "summary" }));
  expect(await section.findByText("Build failed twice on a type error.")).toBeInTheDocument();
  expect(section.getAllByRole("listitem")).toHaveLength(2);
  expect(section.getByText(/Haiku 5\.5 · \$0\.00/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Summarize again" })).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST" && c.path === URL)).toBe(true);
});

test("the latest summary shows when the details open", async () => {
  open(SUMMARY);
  await openDetails();
  expect(await screen.findByText("The resolver retried it and it passed.")).toBeInTheDocument();
});
