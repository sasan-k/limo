import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Board } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const BOARD: Board = {
  project: "shop",
  statuses: ["todo"],
  requirements: ["RQ-1"],
  tickets: [
    {
      id: "TKT-1",
      title: "Ticket TKT-1",
      requirement: "RQ-1",
      status: "todo",
      scope: ["api"],
      scenarios: [],
      depends_on: [],
      build_tries: 0,
      plan_tries: 0,
      part_of: "",
    },
  ],
  queued: [],
  revisions: [],
};

beforeEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

test("Sync issues on the Board rewrites the issues and says what it wrote", async () => {
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": BOARD,
      "POST /api/projects/shop/issues/sync": { status: 200, body: { created: 1, updated: 2 } },
    },
  });
  renderApp("Board");
  await screen.findByTestId("ticket-TKT-1");
  fireEvent.click(screen.getByRole("button", { name: "Sync issues" }));
  await screen.findByText("1 created, 2 updated.");
  expect(calls.some((c) => c.method === "POST" && c.path === "/api/projects/shop/issues/sync")).toBe(true);
  expect(calls.some((c) => c.path === "/api/projects/shop/step")).toBe(false);
});
