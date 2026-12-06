import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { InboxItem } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const ESCALATION: InboxItem = {
  id: "inc-1",
  project: "shop",
  ticket: "TKT-1",
  kind: "budget",
  reason: "budget reached",
  created_at: "2026-11-26T14:05:00+00:00",
  choices: [],
  link: null,
};

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

async function open(page: string): Promise<void> {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: page }));
}

test("A budget hold raises the limit it hit for this ticket only, then continues", async () => {
  const budget = "/api/projects/shop/tickets/TKT-1/budget";
  const routes = {
    current: {
      "/api/inbox": [
        { ...ESCALATION, kind: "budget", reason: "build budget reached: $5.02 of $5.00", link: null },
      ],
      [budget]: {
        ticket: { budget: "$10.00", spent: "$7.40" },
        agents: { build: { budget: "$5.00", spent: "$5.02" } },
      },
      [`PUT ${budget}`]: { status: 200, body: {} },
      "POST /api/inbox/inc-1/continue": { status: 200, body: { run: null, reason: "started" } },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-TKT-1"));
  const amount = await entry.findByLabelText("build budget on TKT-1 ($)");
  await vi.waitFor(() => expect(amount).toHaveValue(10));
  fireEvent.change(amount, { target: { value: "12" } });
  routes.current["/api/inbox"] = [];
  fireEvent.click(entry.getByRole("button", { name: "Raise and continue" }));
  expect(await screen.findByText("Nothing waiting for you.")).toBeInTheDocument();
  const sent = calls.filter((c) => c.method !== "GET");
  expect(sent.map((c) => [c.method, c.path, c.body])).toEqual([
    ["PUT", budget, { amount: 12, agent: "build" }],
    ["POST", "/api/inbox/inc-1/continue", {}],
  ]);
});
