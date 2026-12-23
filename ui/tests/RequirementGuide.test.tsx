import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Requirement, RequirementDetail, Run } from "@/api/types";
import { guideLines } from "@/components/RequirementGuide";

import { renderApp, serveApi } from "./harness";

const BASE = "/api/projects/shop/requirements";
const SUMMARY = "## What this changes\n- The cart shows the tax on its own line\n";
const CHECKS =
  "# How to check RQ-2 in production\n\nThe cart now shows tax.\n\n## Checks\n" +
  "- [x] Open the cart → add 2 apples → the tax line shows $0.60\n" +
  "- [ ] Empty the cart → no tax line\n";

function requirement(overrides: Partial<Requirement> = {}): Requirement {
  return {
    id: "RQ-2",
    title: "Tax on the cart",
    status: "done",
    error: null,
    created_at: "2026-11-27T10:00:00+00:00",
    ...overrides,
  };
}

const GUIDE_RUN: Run = {
  id: "run-g",
  project: "shop",
  agent: "guide",
  requirement: "RQ-2",
  ticket: null,
  status: "running",
  attempt: 1,
  model: "claude-haiku-5-5",
  output: null,
  error: null,
  created_at: "2026-12-07T10:01:00+00:00",
  finished_at: null,
};

function detail(overrides: Partial<RequirementDetail> = {}): RequirementDetail {
  return {
    ...requirement(),
    body: "Show tax on the cart.\n",
    files: [
      { path: "summary.md", content: SUMMARY },
      { path: "check.md", content: CHECKS },
      { path: "map.yaml", content: "requirement: RQ-2\n" },
    ],
    runs: [],
    guide: null,
    revisable: false,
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
  localStorage.setItem("limo-plan-hidden-statuses", "[]");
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

test("the summary shows what the requirement changes in plain words, not as a file", async () => {
  const { view } = await openRequirement(detail({ status: "ticketed" }));
  const summary = within(view.getByRole("region", { name: "what this changes" }));
  expect(summary.getByText(/The cart shows the tax on its own line/)).toBeInTheDocument();
  expect(view.queryByText("summary.md")).toBeNull();
  expect(view.queryByRole("region", { name: "how to check it in production" })).toBeNull();
});

test("a done requirement's guide is a checklist; ticking an item saves it", async () => {
  const { view, calls } = await openRequirement(detail(), {
    [`PUT ${BASE}/RQ-2/guide/items/1`]: { status: 200, body: {} },
  });
  const guide = within(view.getByRole("region", { name: "how to check it in production" }));
  const done = guide.getByRole("checkbox", { name: /add 2 apples/ });
  const next = guide.getByRole("checkbox", { name: /Empty the cart/ });
  expect(done).toBeChecked();
  expect(next).not.toBeChecked();
  expect(view.queryByText("check.md")).toBeNull();
  fireEvent.click(next);
  await waitFor(() =>
    expect(calls.find((c) => c.method === "PUT")).toEqual({
      method: "PUT",
      path: `${BASE}/RQ-2/guide/items/1`,
      body: { checked: true },
    }),
  );
  expect(guide.getByRole("button", { name: "Write guide again" })).toBeInTheDocument();
});

test("while the guide is being written the page says so", async () => {
  const files = detail().files.filter((f) => f.path !== "check.md");
  const { view } = await openRequirement(detail({ files, guide: GUIDE_RUN }));
  expect(view.getByText("Writing the guide…")).toBeInTheDocument();
  expect(view.queryByRole("button", { name: /Write guide/ })).toBeNull();
});

test("a failed guide run shows why and offers Write guide", async () => {
  const files = detail().files.filter((f) => f.path !== "check.md");
  const failed = { ...GUIDE_RUN, status: "failed" as const, error: "budget reached" };
  const { view, calls } = await openRequirement(detail({ files, guide: failed }), {
    [`POST ${BASE}/RQ-2/guide`]: { status: 202, body: GUIDE_RUN },
  });
  expect(view.getByText("The guide run failed: budget reached")).toBeInTheDocument();
  fireEvent.click(view.getByRole("button", { name: "Write guide" }));
  await waitFor(() =>
    expect(calls.some((c) => c.method === "POST" && c.path === `${BASE}/RQ-2/guide`)).toBe(true),
  );
});

test("checklist items are numbered in order, as the engine counts them", () => {
  const lines = guideLines(CHECKS).filter((l) => l.kind === "check");
  expect(lines.map((l) => (l.kind === "check" ? [l.item, l.checked] : null))).toEqual([
    [0, true],
    [1, false],
  ]);
});
