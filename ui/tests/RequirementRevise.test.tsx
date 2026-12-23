import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Requirement, RequirementDetail } from "@/api/types";
import { feedbackEntries } from "@/components/RequirementRevise";

import { renderApp, serveApi } from "./harness";

const BASE = "/api/projects/shop/requirements";
const FEEDBACK =
  "# Feedback on the tickets\n\n## Feedback 1 — 2026-12-07 10:00 UTC\nSplit it: engine first.\n" +
  "**Reply:** Split TKT-4 into TKT-5 (engine) and TKT-6 (UI).\n\n" +
  "## Feedback 2 — 2026-12-07 11:00 UTC\nDrop the UI ticket.\n";

function requirement(overrides: Partial<Requirement> = {}): Requirement {
  return {
    id: "RQ-2",
    title: "Tax on the cart",
    status: "ticketed",
    error: null,
    created_at: "2026-11-27T10:00:00+00:00",
    ...overrides,
  };
}

function detail(overrides: Partial<RequirementDetail> = {}): RequirementDetail {
  return {
    ...requirement(),
    body: "Show tax on the cart.\n",
    files: [
      { path: "map.yaml", content: "requirement: RQ-2\n" },
      { path: "history/rev-1/map.yaml", content: "requirement: RQ-2\n" },
    ],
    runs: [],
    guide: null,
    revisable: true,
    cancel_blocker: "",
    archive_blocker: "",
    tickets: [],
    images: [],
    ...overrides,
  };
}

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

async function openRequirement(d: RequirementDetail, extra: Record<string, unknown> = {}) {
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [requirement({ status: d.status })],
      [`${BASE}/RQ-2`]: d,
      ...extra,
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Plan" }));
  fireEvent.click(
    await within(await screen.findByRole("list", { name: "requirements" })).findByText("Tax on the cart"),
  );
  const view = within(await screen.findByRole("article", { name: "requirement RQ-2" }));
  return { view, calls };
}

test("feedback.md reads as feedback entries with spec's replies", () => {
  expect(feedbackEntries(FEEDBACK)).toEqual([
    {
      n: 1,
      at: "2026-12-07 10:00 UTC",
      text: "Split it: engine first.",
      reply: "Split TKT-4 into TKT-5 (engine) and TKT-6 (UI).",
    },
    { n: 2, at: "2026-12-07 11:00 UTC", text: "Drop the UI ticket.", reply: null },
  ]);
});

test("feedback on ticketed tickets sends Revise tickets", async () => {
  const { view, calls } = await openRequirement(detail(), {
    [`POST ${BASE}/RQ-2/revise`]: { status: 202, body: {} },
  });
  const section = within(view.getByRole("region", { name: "feedback on the tickets" }));
  const send = section.getByRole("button", { name: "Revise tickets" });
  expect(send).toBeDisabled();
  fireEvent.change(section.getByRole("textbox", { name: "feedback on the tickets" }), {
    target: { value: "Split it" },
  });
  fireEvent.click(send);
  await waitFor(() =>
    expect(calls.find((c) => c.method === "POST")).toEqual({
      method: "POST",
      path: `${BASE}/RQ-2/revise`,
      body: { text: "Split it" },
    }),
  );
  expect(view.queryByText("history/rev-1/map.yaml")).toBeNull();
});

test("while spec revises, the thread shows the feedback and that spec is at work", async () => {
  const files = [{ path: "feedback.md", content: FEEDBACK }];
  const { view } = await openRequirement(detail({ status: "specifying", revisable: false, files }));
  const section = within(view.getByRole("region", { name: "feedback on the tickets" }));
  expect(section.getByText(/Split TKT-4 into TKT-5/)).toBeInTheDocument();
  expect(section.getByText("Spec is revising the tickets…")).toBeInTheDocument();
  expect(section.queryByRole("button", { name: "Revise tickets" })).toBeNull();
  expect(view.queryByText("feedback.md")).toBeNull();
});

test("tickets someone started can no longer be revised", async () => {
  const { view } = await openRequirement(detail({ revisable: false }));
  expect(view.queryByRole("region", { name: "feedback on the tickets" })).toBeNull();
});

test("cancel asks once more, then posts cancel", async () => {
  const { view, calls } = await openRequirement(detail(), {
    [`POST ${BASE}/RQ-2/cancel`]: { status: 204, body: null },
  });
  const section = within(view.getByRole("region", { name: "cancel requirement" }));
  fireEvent.click(section.getByRole("button", { name: "Cancel requirement" }));
  expect(section.getByText(/Cancel RQ-2 and all its tickets\?/)).toBeInTheDocument();
  fireEvent.click(section.getByRole("button", { name: "Yes, cancel it" }));
  await waitFor(() =>
    expect(calls.find((c) => c.method === "POST")).toMatchObject({ path: `${BASE}/RQ-2/cancel` }),
  );
});

test("a requirement with built work says why it cannot be cancelled", async () => {
  const { view } = await openRequirement(detail({ cancel_blocker: "TKT-4 is already built" }));
  expect(view.getByText("Cannot cancel: TKT-4 is already built.")).toBeInTheDocument();
  expect(view.queryByRole("button", { name: "Cancel requirement" })).toBeNull();
});

test("archive asks once more, can close issues and MRs, then posts archive", async () => {
  const { view, calls } = await openRequirement(detail(), {
    [`POST ${BASE}/RQ-2/archive`]: { status: 200, body: { issues: [7], mrs: [], errors: [] } },
  });
  const section = within(view.getByRole("region", { name: "archive requirement" }));
  fireEvent.click(section.getByRole("button", { name: "Archive requirement" }));
  fireEvent.click(section.getByRole("checkbox", { name: "Close their open issues and MRs with a comment" }));
  fireEvent.click(section.getByRole("button", { name: "Yes, archive it" }));
  await waitFor(() =>
    expect(calls.find((c) => c.method === "POST")).toMatchObject({
      path: `${BASE}/RQ-2/archive`,
      body: { close_on_host: true },
    }),
  );
});

test("archive counts the open tickets and lists them on demand", async () => {
  const tickets = [
    { id: "TKT-4", title: "Tax line", status: "planned" },
    { id: "TKT-5", title: "Totals", status: "done" },
  ];
  const { view } = await openRequirement(detail({ tickets }));
  const section = within(view.getByRole("region", { name: "archive requirement" }));
  fireEvent.click(section.getByRole("button", { name: "Archive requirement" }));
  expect(section.getByText(/1 open ticket/)).toBeInTheDocument();
  expect(section.queryByRole("list", { name: "open tickets" })).toBeNull();
  fireEvent.click(section.getByRole("button", { name: "Show open tickets" }));
  const list = section.getByRole("list", { name: "open tickets" });
  expect(list).toHaveTextContent("TKT-4Tax line");
  expect(list).not.toHaveTextContent("TKT-5");
});

test("an archived requirement is read only, lists its tickets and can be restored", async () => {
  const tickets = [{ id: "TKT-4", title: "Tax line", status: "planned" }];
  const { view, calls } = await openRequirement(
    detail({ archived_at: "2026-12-10T10:00:00+00:00", tickets }),
    { [`POST ${BASE}/RQ-2/restore`]: { status: 200, body: { issues: [], mrs: [], errors: [] } } },
  );
  expect(view.getByText(/^Archived /)).toBeInTheDocument();
  expect(view.getByRole("region", { name: "tickets" })).toHaveTextContent("TKT-4Tax line");
  expect(view.queryByRole("region", { name: "feedback on the tickets" })).toBeNull();
  expect(view.queryByRole("region", { name: "cancel requirement" })).toBeNull();
  fireEvent.click(view.getByRole("button", { name: "Restore" }));
  await waitFor(() =>
    expect(calls.find((c) => c.method === "POST")).toMatchObject({ path: `${BASE}/RQ-2/restore` }),
  );
});
