import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Board, CostTotals } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const PAGES = ["Agents", "Board", "Inbox", "Prompts", "Cost"];

function costs(overall: string): CostTotals {
  return { per_agent: {}, per_ticket: {}, per_agent_ticket: [], overall };
}

function board(project: string): Board {
  return { project, statuses: ["todo"], features: [] };
}

const ROUTES: Record<string, unknown> = {
  "/api/projects": [{ name: "shop" }, { name: "blog" }],
  "/api/runner": { enabled: false },
  "/api/projects/shop/approval-mode": { approval_mode: "auto" },
  "/api/projects/blog/approval-mode": { approval_mode: "manual" },
  "/api/projects/shop/costs": costs("1.500000"),
  "/api/projects/blog/costs": costs("0.000000"),
  "/api/projects/shop/board": board("shop"),
  "/api/projects/blog/board": board("blog"),
};

beforeEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

/** The header's buttons and selects in document order. */
function headerControls(): Element[] {
  return Array.from(screen.getByRole("banner").querySelectorAll("button, select"));
}

test("FT-208.1 the Project switcher is the last header control, right after the Runner switch, on every page", async () => {
  serveApi({ current: ROUTES });
  renderApp();
  const header = within(screen.getByRole("banner"));
  for (const name of PAGES) {
    fireEvent.click(header.getByRole("button", { name }));
    const select = await header.findByLabelText("Project");
    const controls = headerControls();
    expect(controls[controls.length - 1]).toBe(select);
    expect(controls[controls.length - 2]).toHaveTextContent("Runner off");
    expect(select).toHaveValue("shop");
    expect(screen.getAllByLabelText("Project")).toHaveLength(1);
  }
});

test("FT-208.2 a project chosen in the header drives the Cost and Board pages", async () => {
  const calls = serveApi({ current: ROUTES });
  renderApp();
  const header = within(screen.getByRole("banner"));
  fireEvent.click(header.getByRole("button", { name: "Cost" }));
  await vi.waitFor(() => expect(screen.getByTestId("cost-overall")).toHaveTextContent("$1.50"));
  fireEvent.change(await header.findByLabelText("Project"), { target: { value: "blog" } });
  await vi.waitFor(() => expect(screen.getByTestId("cost-overall")).toHaveTextContent("$0.00"));
  await within(header.getByRole("group", { name: "Runner controls" })).findByRole("button", {
    name: "Approval: Manual",
  });
  fireEvent.click(header.getByRole("button", { name: "Board" }));
  await vi.waitFor(() => expect(calls.some((c) => c.path === "/api/projects/blog/board")).toBe(true));
  expect(calls.some((c) => c.path.startsWith("/api/projects/shop/board"))).toBe(false);
  expect(header.getByLabelText("Project")).toHaveValue("blog");
});

test("FT-208.3 with no projects the header shows no Project switcher and the Runner switch stays", async () => {
  const calls = serveApi({ current: { "/api/projects": [], "/api/runner": { enabled: false } } });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  expect(await screen.findByText("No projects yet.")).toBeInTheDocument();
  expect(calls.some((c) => c.path === "/api/projects")).toBe(true);
  expect(within(screen.getByRole("banner")).queryByLabelText("Project")).toBeNull();
  expect(screen.getByRole("button", { name: "Runner off" })).toBeInTheDocument();
});
