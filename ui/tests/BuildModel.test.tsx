import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { BuildModel } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi } from "./harness";

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

const URL = "/api/projects/shop/tickets/TKT-1/build-model";
const MODELS = {
  source: "built-in",
  models: [
    { id: "claude-haiku-5-5", label: "Haiku 5.5" },
    { id: "claude-sonnet-5", label: "Sonnet 5" },
    { id: "claude-opus-4-8", label: "Opus 4.8" },
  ],
};

function serve(buildModel: BuildModel) {
  return serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-1": { ...detail(), build_model: buildModel },
      "/api/models": MODELS,
      [`PUT ${URL}`]: { status: 200, body: { ...buildModel, model: "claude-opus-4-8", source: "user" } },
      [`DELETE ${URL}`]: { status: 200, body: buildModel },
    },
  });
}

async function panel() {
  renderApp("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  return panel;
}

test("a planned ticket shows the plan's build model and complexity; picking another saves it", async () => {
  const calls = serve({
    model: "claude-sonnet-5",
    source: "plan",
    complexity: "medium",
    plan_model: "claude-sonnet-5",
  });
  const view = await panel();
  const select = await view.findByRole("combobox", { name: "build model" });
  await waitFor(() => expect(select).toHaveValue("claude-sonnet-5"));
  expect(view.getByText("picked by plan · medium complexity")).toBeInTheDocument();
  expect(view.queryByRole("button", { name: "Use plan's pick" })).toBeNull();
  fireEvent.change(select, { target: { value: "claude-opus-4-8" } });
  await waitFor(() =>
    expect(calls).toContainEqual({ method: "PUT", path: URL, body: { model: "claude-opus-4-8" } }),
  );
});

test("a human's pick says so and can go back to the plan's pick", async () => {
  const calls = serve({
    model: "claude-opus-4-8",
    source: "user",
    complexity: "low",
    plan_model: "claude-haiku-5-5",
  });
  const view = await panel();
  expect(await view.findByText("set by you · low complexity")).toBeInTheDocument();
  fireEvent.click(view.getByRole("button", { name: "Use plan's pick" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === URL)).toBe(true));
});

test("the resolver's pick says so with its reason and can go back to the plan's pick", async () => {
  serve({
    model: "claude-opus-4-8",
    source: "resolver",
    reason: "Haiku stopped twice on the auth middleware: Opus",
    complexity: "low",
    plan_model: "claude-haiku-5-5",
  });
  const view = await panel();
  expect(
    await view.findByText("picked by resolver: Haiku stopped twice on the auth middleware: Opus"),
  ).toBeInTheDocument();
  expect(view.getByRole("button", { name: "Use plan's pick" })).toBeInTheDocument();
});
