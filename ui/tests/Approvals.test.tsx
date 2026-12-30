import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Approval, Board, InboxItem } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi } from "./harness";

const BASE = "/api/projects/shop/tickets/TKT-1";

const HELD: InboxItem = {
  id: "run-b1",
  project: "shop",
  ticket: "TKT-1",
  kind: "approval",
  reason: "build finished (attempt 1); approve or reject",
  created_at: "2026-11-26T14:05:00+00:00",
  choices: [],
  link: null,
  stage: "build",
  run_id: "run-b1",
};

const VERIFY_HELD: Approval = {
  run_id: "run-v1",
  ticket: "TKT-1",
  stage: "verify",
  result_status: "verified",
  created_at: "2026-11-26T14:05:00+00:00",
  attempt: 2,
};

/** The board with TKT-1 in `status`; awaiting_approval is one of the statuses the engine reports. */
function heldBoard(status: string): Board {
  const b = board(status);
  return { ...b, statuses: [...b.statuses, "awaiting_approval"] };
}

/** Board routes for TKT-1 in `status`, with its details. */
function boardRoutes(status: string): Record<string, unknown> {
  const d = detail();
  return {
    "/api/projects": [{ name: "shop" }],
    "/api/runner": { enabled: false },
    "/api/inbox": [],
    "/api/projects/shop/board": heldBoard(status),
    "/api/projects/shop/board/TKT-1": { ...d, ticket: { ...d.ticket, status } },
  };
}

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

async function open(page: string): Promise<void> {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: page }));
}

function posts(calls: { method: string; path: string; body: unknown }[]) {
  return calls.filter((c) => c.method === "POST");
}

test("FT-204.7 header switch sets Approval mode to manual for the chosen project", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/runner": { enabled: false },
      "/api/projects/shop/approval-mode": { approval_mode: "auto" },
      "PUT /api/projects/shop/approval-mode": { status: 200, body: { approval_mode: "manual" } },
    },
  };
  const calls = serveApi(routes);
  renderApp();
  const controls = within(await screen.findByRole("group", { name: "Runner controls" }));
  expect(controls.getByRole("button", { name: "Runner off" })).toBeInTheDocument();
  const auto = await controls.findByRole("button", { name: "Approval: Auto" });
  expect(auto).toHaveAttribute("aria-pressed", "false");
  await vi.waitFor(() => expect(auto).toBeEnabled());
  fireEvent.click(auto);
  const manual = await controls.findByRole("button", { name: "Approval: Manual" });
  expect(manual).toHaveAttribute("aria-pressed", "true");
  expect(calls.filter((c) => c.method === "PUT")).toEqual([
    { method: "PUT", path: "/api/projects/shop/approval-mode", body: { approval_mode: "manual" } },
  ]);
});

test("FT-204.8 a failed mode change shows the engine message and keeps the switch", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/runner": { enabled: false },
      "/api/projects/shop/approval-mode": { approval_mode: "auto" },
      "PUT /api/projects/shop/approval-mode": {
        status: 404,
        body: { error: { code: "project_not_found", message: "project shop not found" } },
      },
    },
  };
  serveApi(routes);
  renderApp();
  const controls = within(await screen.findByRole("group", { name: "Runner controls" }));
  const auto = await controls.findByRole("button", { name: "Approval: Auto" });
  await vi.waitFor(() => expect(auto).toBeEnabled());
  fireEvent.click(auto);
  expect(await screen.findByText("project shop not found")).toBeInTheDocument();
  expect(controls.getByRole("button", { name: "Approval: Auto" })).toBeInTheDocument();
});

test("FT-204.9 without a chosen project there is no Approval mode switch", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: { "/api/projects": [], "/api/runner": { enabled: false } },
  };
  const calls = serveApi(routes);
  renderApp();
  const controls = within(await screen.findByRole("group", { name: "Runner controls" }));
  expect(controls.getByRole("button", { name: "Runner off" })).toBeInTheDocument();
  await vi.waitFor(() => expect(calls.some((c) => c.path === "/api/projects")).toBe(true));
  expect(screen.queryByRole("button", { name: /Approval/ })).toBeNull();
  expect(calls.some((c) => c.path.endsWith("/approval-mode"))).toBe(false);
});

test("FT-204.10 Inbox approval shows its stage, run links and decision buttons; Approve clears it", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: {
      "/api/inbox": [HELD],
      [`POST ${BASE}/approve`]: { status: 200, body: { run: null, reason: "no_ready_ticket" } },
    },
  };
  const calls = serveApi(routes);
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-TKT-1"));
  expect(entry.getByText("Finished stage: build")).toBeInTheDocument();
  expect(entry.getByRole("link", { name: "Run log" })).toHaveAttribute("href", "/api/runs/run-b1/tool-calls");
  expect(entry.getByRole("link", { name: "Report" })).toHaveAttribute("href", "/api/runs/run-b1/report");
  expect(entry.getByRole("button", { name: "Approve" })).toBeInTheDocument();
  expect(entry.getByRole("button", { name: "Reject" })).toBeInTheDocument();
  expect(entry.queryByRole("button", { name: "Continue" })).toBeNull();
  routes.current["/api/inbox"] = [];
  fireEvent.click(entry.getByRole("button", { name: "Approve" }));
  expect(await screen.findByText("Nothing waiting for you.")).toBeInTheDocument();
  await vi.waitFor(() => expect(posts(calls).map((c) => c.path)).toEqual([`${BASE}/approve`]));
});

test("FT-204.11 Reject needs a non-blank note of at most 500 characters", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: {
      "/api/inbox": [HELD],
      [`POST ${BASE}/reject`]: { status: 200, body: { run: null, reason: "started" } },
    },
  };
  const calls = serveApi(routes);
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-TKT-1"));
  const note = entry.getByLabelText("Note");
  expect(note).toHaveAttribute("maxlength", "500");
  fireEvent.change(note, { target: { value: "   " } });
  expect(entry.getByRole("button", { name: "Reject" })).toBeDisabled();
  fireEvent.change(note, { target: { value: "Missing the empty-cart case" } });
  expect(entry.getByRole("button", { name: "Reject" })).toBeEnabled();
  fireEvent.click(entry.getByRole("button", { name: "Reject" }));
  await vi.waitFor(() =>
    expect(posts(calls)).toEqual([
      {
        method: "POST",
        path: `${BASE}/reject`,
        body: { note: "Missing the empty-cart case" },
      },
    ]),
  );
});

test("FT-204.12 a decision the engine refuses shows its message in the entry", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: {
      "/api/inbox": [HELD],
      [`POST ${BASE}/approve`]: {
        status: 409,
        body: { error: { code: "not_awaiting_approval", message: "TKT-1 is not awaiting approval" } },
      },
    },
  };
  serveApi(routes);
  await open("Inbox");
  const entry = within(await screen.findByTestId("inbox-TKT-1"));
  fireEvent.click(entry.getByRole("button", { name: "Approve" }));
  expect(await entry.findByText("TKT-1 is not awaiting approval")).toBeInTheDocument();
});

async function openTicket(routes: Record<string, unknown>) {
  const calls = serveApi({ current: routes });
  await open("Board");
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  return { calls, panel: within(await screen.findByRole("dialog", { name: "ticket TKT-1" })) };
}

test("FT-204.13 ticket details show the finished stage, attempt, links and decision buttons", async () => {
  const { panel } = await openTicket({
    ...boardRoutes("awaiting_approval"),
    [`${BASE}/approval`]: VERIFY_HELD,
  });
  const approval = within(await panel.findByRole("region", { name: "approval" }));
  expect(await approval.findByText("Finished stage: verify")).toBeInTheDocument();
  expect(approval.getByText("Attempt 2")).toBeInTheDocument();
  expect(approval.getByRole("link", { name: "Run log" })).toHaveAttribute(
    "href",
    "/api/runs/run-v1/tool-calls",
  );
  expect(approval.getByRole("link", { name: "Report" })).toHaveAttribute("href", "/api/runs/run-v1/report");
  expect(approval.getByRole("button", { name: "Approve" })).toBeInTheDocument();
  expect(approval.getByRole("button", { name: "Reject" })).toBeInTheDocument();
});

test("FT-204.14 a failed approval lookup in details shows the error and no decision buttons", async () => {
  const { panel } = await openTicket(boardRoutes("awaiting_approval"));
  const approval = within(await panel.findByRole("region", { name: "approval" }));
  expect(await approval.findByText(/failed: 404/)).toBeInTheDocument();
  expect(approval.queryByRole("button", { name: "Approve" })).toBeNull();
});

test("FT-204.15 details of a ticket not awaiting approval show no approval", async () => {
  const { calls, panel } = await openTicket(boardRoutes("planned"));
  expect(await panel.findByRole("heading", { name: "Cart shows a total" })).toBeInTheDocument();
  expect(panel.queryByRole("region", { name: "approval" })).toBeNull();
  expect(calls.some((c) => c.path === `${BASE}/approval`)).toBe(false);
});

test("FT-204.16 a ticket awaiting approval sits in the awaiting approval column", async () => {
  serveApi({ current: boardRoutes("awaiting_approval") });
  await open("Board");
  const column = within(await screen.findByRole("region", { name: "awaiting approval" }));
  expect(column.getByTestId("ticket-TKT-1")).toBeInTheDocument();
});

const PROOF = {
  qa: {
    round: 2,
    result: "passed",
    summary: "The total shows.",
    checks: [
      {
        title: "Total",
        result: "passed",
        note: "Saw $6.00",
        evidence: ["cart.webm", "cart-total.png", "get.json"],
      },
    ],
  },
  docs: { result: "updated", summary: "README covers totals.", files: ["README.md"] },
};
const GET_CART = {
  kind: "http",
  command: "curl http://127.0.0.1:1/cart",
  status: 200,
  headers: ["HTTP/1.1 200 OK", "Content-Type: application/json"],
  body: '{"total":6}',
};

test("the QA proof shows its video, screenshot and response, and Send back posts the note", async () => {
  const held: InboxItem = { ...HELD, stage: "qa", reason: "QA tried the change" };
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/runner": { enabled: false },
      "/api/inbox": [held],
      [`${BASE}/proof`]: PROOF,
      [`${BASE}/proof/2/get.json`]: GET_CART,
      [`${BASE}/reject`]: { run: null, reason: "no_ready_ticket" },
    },
  });
  await open("Inbox");
  const item = within(await screen.findByTestId("inbox-TKT-1"));
  expect(await item.findByText("It works")).toBeInTheDocument();
  expect(item.getByLabelText("Video: Total")).toHaveAttribute("src", `${BASE}/proof/2/cart.webm`);
  expect(item.getByRole("img", { name: /Screenshot: Total/ })).toHaveAttribute(
    "src",
    `${BASE}/proof/2/cart-total.png`,
  );
  expect(await item.findByText("$ curl http://127.0.0.1:1/cart")).toBeInTheDocument();
  expect(item.getByLabelText("response")).toHaveTextContent('"total": 6');
  expect(item.getByText("README covers totals.")).toBeInTheDocument();
  fireEvent.change(item.getByLabelText("Note"), { target: { value: "Show tax" } });
  fireEvent.click(item.getByRole("button", { name: "Send back to Build" }));
  await vi.waitFor(() =>
    expect(posts(calls)).toMatchObject([{ path: `${BASE}/reject`, body: { note: "Show tax" } }]),
  );
});
