import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Approval, Board, InboxItem } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const BASE = "/api/projects/shop/features/cart/tickets/TKT-1";
const STATUSES = [
  "todo",
  "planned",
  "built",
  "verified",
  "review",
  "done",
  "blocked",
  "abandoned",
  "awaiting_approval",
];

const HELD: InboxItem = {
  id: "run-b1",
  project: "shop",
  feature: "cart",
  ticket: "TKT-1",
  kind: "approval",
  reason: "build finished (attempt 1); approve or reject",
  created_at: "2026-11-26T14:05:00+00:00",
  link: null,
  stage: "build",
  run_id: "run-b1",
};

const VERIFY_HELD: Approval = {
  run_id: "run-v1",
  feature: "cart",
  ticket: "TKT-1",
  stage: "verify",
  result_status: "verified",
  created_at: "2026-11-26T14:05:00+00:00",
  attempt: 2,
};

function board(tkt1Status: string): Board {
  return {
    project: "shop",
    statuses: STATUSES,
    requirements: ["cart"],
    features: [
      {
        name: "cart",
        tickets: [
          {
            id: "TKT-1",
            title: "Cart shows a total",
            status: tkt1Status,
            depends_on: [],
            build_tries: 0,
            plan_tries: 0,
          },
          {
            id: "TKT-2",
            title: "Cart total includes tax",
            status: "todo",
            depends_on: ["TKT-1"],
            build_tries: 0,
            plan_tries: 0,
          },
        ],
      },
    ],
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

test("FT-204.13 Board ticket Details shows the finished stage, attempt, links and decision buttons", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/runner": { enabled: false },
      "/api/inbox": [],
      "/api/projects/shop/board": board("awaiting_approval"),
      [`${BASE}/approval`]: VERIFY_HELD,
    },
  };
  serveApi(routes);
  await open("Board");
  fireEvent.click(await screen.findByRole("button", { name: "Open TKT-1" }));
  const detail = within(await screen.findByRole("region", { name: "ticket TKT-1" }));
  expect(await detail.findByText("Finished stage: verify")).toBeInTheDocument();
  expect(detail.getByText("Attempt 2")).toBeInTheDocument();
  expect(detail.getByRole("link", { name: "Run log" })).toHaveAttribute(
    "href",
    "/api/runs/run-v1/tool-calls",
  );
  expect(detail.getByRole("link", { name: "Report" })).toHaveAttribute("href", "/api/runs/run-v1/report");
  expect(detail.getByRole("button", { name: "Approve" })).toBeInTheDocument();
  expect(detail.getByRole("button", { name: "Reject" })).toBeInTheDocument();
});

test("FT-204.14 a failed approval lookup in Details shows the error and no decision buttons", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/runner": { enabled: false },
      "/api/inbox": [],
      "/api/projects/shop/board": board("awaiting_approval"),
    },
  };
  serveApi(routes);
  await open("Board");
  fireEvent.click(await screen.findByRole("button", { name: "Open TKT-1" }));
  const detail = within(await screen.findByRole("region", { name: "ticket TKT-1" }));
  expect(await detail.findByText(/failed: 404/)).toBeInTheDocument();
  expect(detail.queryByRole("button", { name: "Approve" })).toBeNull();
});

test("FT-204.15 Details of a ticket not awaiting approval shows no approval", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/runner": { enabled: false },
      "/api/inbox": [],
      "/api/projects/shop/board": board("todo"),
    },
  };
  const calls = serveApi(routes);
  await open("Board");
  fireEvent.click(await screen.findByRole("button", { name: "Open TKT-1" }));
  const detail = within(await screen.findByRole("region", { name: "ticket TKT-1" }));
  expect(detail.getByText("Cart shows a total")).toBeInTheDocument();
  expect(detail.getByText(/todo/)).toBeInTheDocument();
  expect(detail.queryByRole("button", { name: "Approve" })).toBeNull();
  expect(calls.some((c) => c.path === `${BASE}/approval`)).toBe(false);
});

test("FT-204.16 a ticket awaiting approval sits in the awaiting approval column", async () => {
  const routes: { current: Record<string, unknown> } = {
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/runner": { enabled: false },
      "/api/inbox": [],
      "/api/projects/shop/board": board("awaiting_approval"),
    },
  };
  serveApi(routes);
  await open("Board");
  const column = within(await screen.findByRole("region", { name: "cart awaiting approval" }));
  expect(column.getByText("TKT-1")).toBeInTheDocument();
  expect(column.getByText("awaiting approval")).toBeInTheDocument();
});
