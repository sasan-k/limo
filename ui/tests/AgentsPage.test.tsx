import { act, fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { card, FakeEventSource, renderApp, serveApi, serveCards } from "./harness";

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

function field(agent: string, name: string): string {
  const el = within(screen.getByTestId(`agent-card-${agent}`)).getByText(
    (_, node) => node?.getAttribute("data-field") === name,
  );
  return el.textContent ?? "";
}

test("FT-12.6 card shows model, state, ticket, cost and last run", async () => {
  serveCards({ current: [card()] });
  renderApp("Agents");
  await screen.findByTestId("agent-card-build");
  expect(screen.getByRole("combobox", { name: "build model" })).toHaveValue("claude-haiku-5-5");
  expect(field("build", "state")).toBe("idle");
  expect(field("build", "ticket")).toBe("TKT-1");
  expect(field("build", "cost")).toBe("$0.40");
  expect(field("build", "last run")).toBe("52k");
  expect(field("build", "duration")).toBe("4 min");
  expect(field("build", "finished")).toBe("11-26 09:05");
  expect(field("build", "tries")).toBe("1");
});

test("FT-12.7 run.started event turns the card active without reload", async () => {
  const cards = { current: [card()] };
  serveCards(cards);
  renderApp("Agents");
  await screen.findByTestId("agent-card-build");
  expect(FakeEventSource.last?.url).toBe("/api/events");
  cards.current = [card({ state: "active" })];
  act(() => FakeEventSource.last?.emit("run.started"));
  await vi.waitFor(() => expect(field("build", "state")).toBe("active"));
  expect(field("build", "ticket")).toBe("TKT-1");
  const working = screen.getByRole("region", { name: "working now" });
  expect(within(working).getByTestId("agent-card-build")).toBeInTheDocument();
});

test("FT-12.8 incident.opened event turns the card stuck without reload", async () => {
  const cards = { current: [card({ last_run: { ...card().last_run!, status: "failed" } })] };
  serveCards(cards);
  renderApp("Agents");
  await screen.findByTestId("agent-card-build");
  cards.current = [card({ state: "stuck" })];
  act(() => FakeEventSource.last?.emit("incident.opened"));
  await vi.waitFor(() => expect(field("build", "state")).toBe("stuck"));
});

test("FT-12.11 engine error shows a load error", async () => {
  serveCards({ current: [] }, 500);
  renderApp("Agents");
  expect(await screen.findByText("Could not load agents.")).toBeInTheDocument();
});

test("idle agents are listed below an empty Working now section", async () => {
  serveCards({ current: [card(), card({ agent: "plan", state: "stuck" })] });
  renderApp("Agents");
  await screen.findByTestId("agent-card-build");
  expect(
    within(screen.getByRole("region", { name: "working now" })).getByText("No agent is working."),
  ).toBeVisible();
  const rest = within(screen.getByRole("region", { name: "agents" })).getAllByTestId(/^agent-card-/);
  expect(rest.map((el) => el.dataset.state)).toEqual(["stuck", "idle"]);
});

test("picking a model on a card saves it for that agent", async () => {
  const calls = serveApi({
    current: {
      "/api/agent-cards": [card()],
      "/api/models": {
        source: "built-in",
        models: [{ id: "claude-sonnet-5-5", label: "Sonnet 5.5" }],
        base_url: null,
        fetched_at: null,
      },
      "PUT /api/agents/build/model": { status: 200, body: { name: "build", prompt: "", references: [] } },
    },
  });
  renderApp("Agents");
  const picker = await screen.findByRole("combobox", { name: "build model" });
  await within(picker).findByRole("option", { name: "Sonnet 5.5" });
  fireEvent.change(picker, { target: { value: "claude-sonnet-5-5" } });
  await vi.waitFor(() =>
    expect(calls).toContainEqual({
      method: "PUT",
      path: "/api/agents/build/model",
      body: { model: "claude-sonnet-5-5" },
    }),
  );
});

test("the sidebar always shows this month's cost of all projects, not the total", async () => {
  const total = { overall: "99.000000", month: "12.345000" };
  serveApi({ current: { "/api/agent-cards": [card()], "/api/costs/total": total } });
  renderApp("Agents");
  expect(await screen.findByRole("status", { name: "cost this month $12.35" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  expect(screen.getByRole("status", { name: "cost this month $12.35" })).toBeInTheDocument();
});

test("runs list shows each run newest first: agent, ticket, result and cost", async () => {
  const run = {
    id: "r1",
    project: "shop",
    agent: "verify",
    requirement: null,
    ticket: "TKT-202",
    status: "succeeded",
    attempt: 2,
    started_at: "2026-11-26T14:05:00+00:00",
    finished_at: "2026-11-26T14:09:00+00:00",
    result: "built → blocked",
    outcome: "moved",
    cost: "1.234567",
  };
  serveApi({
    current: {
      "/api/agent-cards": [card()],
      "/api/agent-runs?limit=100": [
        run,
        { ...run, id: "r2", agent: "build", result: "stayed planned", outcome: "no_change" },
      ],
    },
  });
  renderApp("Agents");
  const row = await screen.findByTestId("agent-run-r1");
  expect(row).toHaveTextContent("verify");
  expect(row).toHaveTextContent("TKT-202 · try 2");
  expect(row).toHaveTextContent("built → blocked");
  expect(row).toHaveTextContent("$1.23");
  expect(row).toHaveTextContent("11-26 09:05");
  const rows = within(screen.getByRole("region", { name: "agent runs" })).getAllByTestId(/^agent-run-/);
  expect(rows.map((el) => el.dataset.testid)).toEqual(["agent-run-r1", "agent-run-r2"]);
  expect(within(rows[1]).getByText("stayed planned").closest("[data-tone]")).toHaveAttribute(
    "data-tone",
    "warning",
  );
});

test("the top bar glows with what is working while an agent runs, opens Agents, and hides when all idle", async () => {
  const cards = { current: [card({ state: "active" })] };
  serveCards(cards);
  renderApp("Home");
  const badge = await screen.findByRole("button", { name: "Agents working: build · TKT-1" });
  expect(badge).toHaveTextContent("build · TKT-1");
  cards.current = [card({ state: "active" }), card({ agent: "plan", ticket: "TKT-2", state: "active" })];
  act(() => FakeEventSource.last?.emit("run.started"));
  await vi.waitFor(() => expect(badge).toHaveTextContent("2 agents working"));
  fireEvent.click(badge);
  expect(await screen.findByTestId("agent-card-build")).toBeInTheDocument();
  cards.current = [card()];
  act(() => FakeEventSource.last?.emit("run.finished"));
  await vi.waitFor(() => expect(screen.queryByRole("button", { name: /Agents working/ })).toBeNull());
});
