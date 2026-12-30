import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { AuditTurn, CostTotals, RunAudit, TokenAudit } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const COSTS: CostTotals = {
  per_agent: {},
  per_ticket: {},
  per_agent_ticket: [],
  per_requirement: [
    { requirement: "RQ-1", title: "Cart", status: "done", tickets: ["TKT-1"], cost: "1.500000" },
  ],
  overall: "1.500000",
};

function turn(n: number, read: number, missed: number, gap: number | null): AuditTurn {
  return {
    session: 1,
    turn: n,
    context_tokens: 20000,
    output_tokens: 100,
    at: null,
    input_tokens: 5,
    cache_read_tokens: read,
    cache_write_tokens: 20000 - read,
    cache_write_1h_tokens: 0,
    tools: ["read_file src/cart.py"],
    gap_s: gap,
    missed_cache: missed,
  };
}

const RUN: RunAudit = {
  run_id: "run-1",
  agent: "build",
  ticket: "TKT-1",
  requirement: null,
  args: null,
  attempt: 2,
  status: "succeeded",
  model: "claude-haiku-5-5",
  created_at: "2026-12-09T10:00:00Z",
  cost: "1.500000",
  tokens: { input: 10, output: 200, cache_read: 300000, cache_write: 60000 },
  transcript: true,
  sessions: 1,
  turns: 2,
  sent_tokens: 40000,
  fixed_tokens: 20000,
  tool_calls: 4,
  failed_calls: 1,
  tools: [{ tool: "read_file", calls: 3, chars: 80000, resent_tokens: 50000 }],
  turn_rows: [turn(1, 0, 20000, null), turn(2, 0, 20000, 700)],
};

const AUDIT: TokenAudit = {
  scope: "TKT-1",
  costly: [
    {
      run_id: "run-1",
      agent: "build",
      ticket: "TKT-1",
      attempt: 2,
      status: "succeeded",
      model: "claude-haiku-5-5",
      cost: "1.500000",
      share: 0.5,
      usual_cost: "0.300000",
      times_usual: 5,
      parts: [
        { kind: "cache_read", tokens: 300000, cost: "0.900000" },
        { kind: "output", tokens: 200, cost: "0.600000" },
      ],
      reasons: [
        { kind: "repeat_run", cost: "1.500000", detail: "attempt 2 of this agent on the same work" },
        { kind: "other_model", cost: null, detail: "most of this agent's runs use another model" },
      ],
      started_after: "verify attempt 1 (succeeded): lint failed",
      note: null,
      big_results: [],
    },
  ],
  runs: [RUN, { ...RUN, run_id: "run-2", agent: "plan", transcript: false, turn_rows: [], turns: 0 }],
  totals: { input: 20, output: 400, cache_read: 600000, cache_write: 120000 },
  cost: "3.000000",
  by_agent: [],
  by_tool: [{ tool: "read_file", calls: 6, chars: 160000, resent_tokens: 100000 }],
  refreshes: [
    {
      run_id: "run-1",
      agent: "build",
      session: 1,
      turn: 2,
      at: null,
      tokens: 20000,
      cause: "expired",
      detail: "12 min since the previous turn (cache lasts 5 min); waited on: run_command pytest",
    },
  ],
  waste: [
    {
      kind: "repeat_read",
      run_id: "run-1",
      agent: "build",
      target: "read_file src/cart.py",
      tokens: 6000,
      detail: "read 2× in this run",
    },
  ],
  unknowns: ["1 of 2 runs have no transcript (plan run-2)"],
};

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

test("the Tokens page audits a ticket and starts the auditor on Analyze", async () => {
  const routes = {
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/costs": COSTS,
      "/api/projects/shop/token-audit/TKT-1": AUDIT,
      "/api/projects/shop/token-audit/TKT-1/analysis": { run: null, report: null },
      "POST /api/projects/shop/token-audit/TKT-1/analysis": { status: 202, body: { id: "a1" } },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  renderApp("Tokens");
  const pick = await screen.findByRole("combobox", { name: "Audit" });
  await screen.findByRole("option", { name: /TKT-1/ });
  fireEvent.change(pick, { target: { value: "TKT-1" } });
  expect(await screen.findByText("Where the tokens went")).toBeInTheDocument();
  const costly = within(screen.getByRole("region", { name: "High cost runs" }));
  expect(costly.getByText(/50% of the total · 5× its usual \$0\.30/)).toBeInTheDocument();
  expect(costly.getByText("Done again")).toBeInTheDocument();
  expect(costly.getByText("Another model")).toBeInTheDocument();
  expect(costly.getByText(/Re-sending the session ≈\$0\.90 \(60%\)/)).toBeInTheDocument();
  expect(costly.getByText(/verify attempt 1 \(succeeded\): lint failed/)).toBeInTheDocument();
  expect(screen.getByText("83%")).toBeInTheDocument(); // cache read share of the prompt
  expect(screen.getByText("Cache expired")).toBeInTheDocument();
  expect(screen.getByText(/waited on: run_command pytest/)).toBeInTheDocument();
  expect(screen.getByText("Read again")).toBeInTheDocument();
  expect(screen.getByText(/No transcript: tools read_file ×3/)).toBeInTheDocument();
  expect(screen.getByText("1 of 2 runs have no transcript (plan run-2)")).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "prompt size per turn, build run" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Analyze" }));
  await vi.waitFor(() =>
    expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/token-audit/TKT-1/analysis"))).toBe(
      true,
    ),
  );
});

test("the auditor's report shows once written", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/costs": COSTS,
      "/api/projects/shop/token-audit/RQ-1": { ...AUDIT, scope: "RQ-1" },
      "/api/projects/shop/token-audit/RQ-1/analysis": {
        run: { id: "a1", status: "succeeded", model: "claude-sonnet-5-5", cost: "0.200000" },
        report: "# Token audit of RQ-1\n\n## Fixes\n1. Read cart.py once",
      },
    },
  });
  renderApp("Tokens");
  const pick = await screen.findByRole("combobox", { name: "Audit" });
  await screen.findByRole("option", { name: /RQ-1 · Cart/ });
  fireEvent.change(pick, { target: { value: "RQ-1" } });
  expect(await screen.findByText(/Read cart.py once/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Analyze again" })).toBeEnabled();
});
