import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { ContextReport } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi } from "./harness";

const TURN = {
  input_tokens: 0,
  cache_read_tokens: 0,
  cache_write_tokens: 0,
  cache_write_1h_tokens: 0,
  tools: [],
};

const REPORT: ContextReport = {
  run_id: "run-1",
  sent_tokens: 36000,
  output_tokens: 500,
  sessions: [
    {
      session: 1,
      agent: "plan",
      model: "claude-opus-5-5",
      system_prompt_chars: 21000,
      task_chars: 12,
      tools_chars: 4000,
      first_context_tokens: 8000,
      turns: [
        { turn: 1, context_tokens: 8000, output_tokens: 100, ...TURN },
        { turn: 2, context_tokens: 12000, output_tokens: 200, ...TURN },
        { turn: 3, context_tokens: 16000, output_tokens: 200, ...TURN },
      ],
    },
  ],
  top_reads: [
    {
      session: 1,
      turn: 1,
      tool: "read_file",
      target: "src/cart.py",
      chars: 9000,
      failed: false,
      cut: false,
      tokens: 2250,
      resent_turns: 2,
      resent_tokens: 4500,
    },
  ],
  repeats: [{ tool: "read_file", target: "src/cart.py", count: 2, chars: 18000 }],
  by_tool: [{ tool: "read_file", calls: 2, chars: 18000, resent_tokens: 6750 }],
};

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

function ticketRoutes(): Record<string, unknown> {
  return {
    "/api/projects": [{ name: "shop" }],
    "/api/runner": { enabled: false },
    "/api/inbox": [],
    "/api/projects/shop/board": board("planned"),
    "/api/projects/shop/board/TKT-1": detail(),
  };
}

async function openRunContext() {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  fireEvent.click(await panel.findByText("Context")); // the newest turn starts open
  return panel;
}

test("the Settings page switch turns the context audit on", async () => {
  const routes = {
    current: {
      "/api/agent-cards": [],
      "/api/projects": [],
      "/api/context-audit": { enabled: false },
      "PUT /api/context-audit": { status: 200, body: { enabled: true } },
      "/api/triage": { enabled: true },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  renderApp("Settings");
  const off = await screen.findByRole("button", { name: "Context audit: Off" });
  await vi.waitFor(() => expect(off).toBeEnabled());
  fireEvent.click(off);
  const on = await screen.findByRole("button", { name: "Context audit: On" });
  expect(on).toHaveAttribute("aria-pressed", "true");
  expect(calls.filter((c) => c.method === "PUT")).toEqual([
    { method: "PUT", path: "/api/context-audit", body: { enabled: true } },
  ]);
});

test("the Settings page switch turns triage off (on by default)", async () => {
  const calls = serveApi({
    current: {
      "/api/agent-cards": [],
      "/api/projects": [],
      "/api/context-audit": { enabled: false },
      "/api/triage": { enabled: true },
      "PUT /api/triage": { status: 200, body: { enabled: false } },
    },
  });
  renderApp("Settings");
  const on = await screen.findByRole("button", { name: "Triage: On" });
  await vi.waitFor(() => expect(on).toBeEnabled());
  fireEvent.click(on);
  expect(await screen.findByRole("button", { name: "Triage: Off" })).toHaveAttribute("aria-pressed", "false");
  expect(calls.filter((c) => c.method === "PUT")).toEqual([
    { method: "PUT", path: "/api/triage", body: { enabled: false } },
  ]);
});

test("a run's Context shows the fixed part, turns, biggest reads and repeats", async () => {
  serveApi({ current: { ...ticketRoutes(), "/api/runs/run-1/context": REPORT } });
  const panel = await openRunContext();
  expect(await panel.findByText(/Sent 36k tokens over all turns/)).toBeInTheDocument();
  expect(panel.getByText(/3 turns · fixed part 8k tokens/)).toBeInTheDocument();
  expect(panel.getByRole("img", { name: "context per turn, session 1" })).toBeInTheDocument();
  const reads = within(panel.getByRole("table"));
  expect(reads.getByText("src/cart.py")).toBeInTheDocument();
  expect(reads.getByText("9k chars × 2")).toBeInTheDocument();
  expect(panel.getByText("2× read_file src/cart.py")).toBeInTheDocument();
});

test("a run without a transcript says it was not recorded", async () => {
  serveApi({ current: ticketRoutes() });
  const panel = await openRunContext();
  expect(await panel.findByText(/Not recorded/)).toBeInTheDocument();
});
