import { cleanup, fireEvent, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Board, BoardTicket } from "@/api/types";

import { type ApiCall, renderApp, serveApi } from "./harness";

const SHOP = "/api/projects/shop/board";

function ticket(id: string, title: string, requirement: string): BoardTicket {
  return {
    id,
    title,
    requirement,
    status: "todo",
    scope: ["ui"],
    scenarios: [],
    depends_on: [],
    build_tries: 0,
    plan_tries: 0,
    part_of: "",
  };
}

function board(project: string, requirements: string[], tickets: BoardTicket[]): Board {
  return { project, statuses: ["todo"], requirements, tickets, queued: [], revisions: [] };
}

const RQ1 = [ticket("TKT-1", "Runner works", "RQ-1")];
const TKT20 = ticket("TKT-20", "Projects page lists projects", "RQ-2");
const RQ2 = [TKT20, ticket("TKT-21", "Header remembers choice", "RQ-2")];

const ROUTES = {
  current: {
    "/api/projects": [{ name: "shop" }, { name: "other" }],
    [SHOP]: board("shop", ["RQ-1", "RQ-2"], [...RQ1, ...RQ2]),
    [`${SHOP}?requirement=RQ-2`]: board("shop", ["RQ-1", "RQ-2"], RQ2),
    [`${SHOP}?requirement=RQ-2&text=project`]: board("shop", ["RQ-1", "RQ-2"], [TKT20]),
    "/api/projects/other/board": board("other", ["RQ-7"], [ticket("TKT-70", "Other ticket", "RQ-7")]),
  } as Record<string, unknown>,
};

beforeEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

async function openBoard(): Promise<void> {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
}

async function reload(): Promise<void> {
  cleanup();
  await openBoard();
}

/** Opens the Board and filters it by RQ-2 and "project" (TKT-20 shown, TKT-21 hidden). */
async function filterRq2Project(): Promise<void> {
  await openBoard();
  await screen.findByTestId("ticket-TKT-1");
  fireEvent.change(screen.getByLabelText("Requirement"), { target: { value: "RQ-2" } });
  fireEvent.change(screen.getByLabelText("Search"), { target: { value: "project" } });
  await screen.findByTestId("ticket-TKT-20");
  await vi.waitFor(() => expect(screen.queryByTestId("ticket-TKT-21")).toBeNull());
}

function lastGet(calls: ApiCall[], prefix: string): string | undefined {
  return calls.filter((c) => c.method === "GET" && c.path.startsWith(prefix)).at(-1)?.path;
}

/** Unfiltered Board: Requirement "All", empty Search, every ticket of shop shown. */
function expectUnfiltered(): void {
  expect(screen.getByLabelText("Requirement")).toHaveValue("All");
  expect(screen.getByLabelText("Search")).toHaveValue("");
  expect(screen.getByTestId("ticket-TKT-1")).toBeTruthy();
  expect(screen.getByTestId("ticket-TKT-20")).toBeTruthy();
  expect(screen.getByTestId("ticket-TKT-21")).toBeTruthy();
}

test("FT-207.1 board filter is remembered across reload", async () => {
  const calls = serveApi(ROUTES);
  await filterRq2Project();
  await reload();
  await screen.findByTestId("ticket-TKT-20");
  await vi.waitFor(() => {
    expect(screen.getByLabelText("Requirement")).toHaveValue("RQ-2");
    expect(screen.getByLabelText("Search")).toHaveValue("project");
  });
  expect(screen.queryByTestId("ticket-TKT-21")).toBeNull();
  expect(screen.queryByTestId("ticket-TKT-1")).toBeNull();
  expect(lastGet(calls, SHOP)).toBe(`${SHOP}?requirement=RQ-2&text=project`);
});

test("FT-207.2 Clear resets the filter and the reset is remembered", async () => {
  const calls = serveApi(ROUTES);
  await filterRq2Project();
  fireEvent.click(screen.getByRole("button", { name: "Clear" }));
  await vi.waitFor(() => expectUnfiltered());
  fireEvent.click(screen.getByRole("button", { name: "Clear" }));
  await vi.waitFor(() => expectUnfiltered());
  await reload();
  await vi.waitFor(() => expectUnfiltered());
  expect(lastGet(calls, SHOP)).toBe(SHOP);
});

test("FT-207.3 switching project resets the filter and does not restore it", async () => {
  const calls = serveApi(ROUTES);
  await filterRq2Project();
  fireEvent.change(screen.getByLabelText("Project"), { target: { value: "other" } });
  await screen.findByTestId("ticket-TKT-70");
  await vi.waitFor(() => {
    expect(screen.getByLabelText("Requirement")).toHaveValue("All");
    expect(screen.getByLabelText("Search")).toHaveValue("");
  });
  expect(calls.some((c) => c.path === "/api/projects/other/board")).toBe(true);
  expect(calls.some((c) => c.path.startsWith("/api/projects/other/board?"))).toBe(false);
  fireEvent.change(screen.getByLabelText("Project"), { target: { value: "shop" } });
  await screen.findByTestId("ticket-TKT-1");
  await vi.waitFor(() => expectUnfiltered());
});

test("FT-207.4 blank text is capped at 200 characters and not sent", async () => {
  const calls = serveApi(ROUTES);
  await openBoard();
  await screen.findByTestId("ticket-TKT-1");
  const search = screen.getByLabelText("Search");
  expect(search).toHaveAttribute("maxLength", "200");
  fireEvent.change(search, { target: { value: "   " } });
  expect(screen.getByTestId("ticket-TKT-1")).toBeTruthy();
  expect(screen.getByTestId("ticket-TKT-21")).toBeTruthy();
  expect(calls.some((c) => c.path.includes("text="))).toBe(false);
});

test("FT-207.5 malformed stored filter gives the empty filter", async () => {
  localStorage.setItem("limo-board-filter", "{not json");
  const calls = serveApi(ROUTES);
  await openBoard();
  await screen.findByTestId("ticket-TKT-1");
  expectUnfiltered();
  expect(calls.some((c) => c.path === SHOP)).toBe(true);
});

test("FT-207.6 engine error is shown and Clear recovers", async () => {
  localStorage.setItem(
    "limo-board-filter",
    JSON.stringify({ project: "shop", requirement: "RQ-9", text: "" }),
  );
  serveApi(ROUTES);
  await openBoard();
  await screen.findByText(/failed: 404/);
  fireEvent.click(screen.getByRole("button", { name: "Clear" }));
  await vi.waitFor(() => {
    expect(screen.getByTestId("ticket-TKT-1")).toBeTruthy();
    expect(screen.queryByText(/failed: 404/)).toBeNull();
  });
});
