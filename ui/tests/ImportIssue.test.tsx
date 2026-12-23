import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Requirement, RequirementDetail } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const BASE = "/api/projects/shop/requirements";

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
    files: [],
    runs: [],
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
});

async function openPlan(): Promise<void> {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Plan" }));
  await screen.findByLabelText("New requirements");
}

test("Import issue makes a requirement from an issue and shows where it came from", async () => {
  const source = {
    number: 12,
    url: "https://github.com/acme/shop/issues/12",
    branch: "12-posts",
    pr: 9,
    pr_url: "https://github.com/acme/shop/pull/9",
  };
  const imported = requirement({ id: "RQ-5", title: "List posts", status: "new", source });
  const routes = {
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [] as Requirement[],
      [`POST ${BASE}/import`]: { status: 201, body: imported },
      [`${BASE}/RQ-5`]: detail({ ...imported, files: [], runs: [] }),
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await openPlan();
  const button = screen.getByRole("button", { name: "Import issue" });
  expect(button).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Issue"), { target: { value: "#12" } });
  routes.current[BASE] = [imported];
  fireEvent.click(button);
  const view = within(await screen.findByRole("article", { name: "requirement RQ-5" }));
  expect(view.getByRole("link", { name: /Imported from issue #12/ })).toHaveAttribute("href", source.url);
  expect(view.getByText("12-posts")).toBeInTheDocument();
  expect(view.getByRole("link", { name: /MR\/PR #9/ })).toHaveAttribute("href", source.pr_url);
  expect(calls.find((c) => c.method === "POST")).toEqual({
    method: "POST",
    path: `${BASE}/import`,
    body: { issue: "#12" },
  });
});

test("A changed issue offers to bring its changes in", async () => {
  const source = { number: 12, url: "https://github.com/acme/shop/issues/12", branch: "", pr: 0, pr_url: "" };
  const item = requirement({ id: "RQ-5", status: "new", source });
  const changed = { text: "# List posts\n\nNewest first.", action: "update" as const };
  const routes = {
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [item],
      [`${BASE}/RQ-5`]: detail({ ...item, files: [], runs: [], source_change: changed }),
      [`POST ${BASE}/RQ-5/source`]: { status: 200, body: item },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await openPlan();
  fireEvent.click(await screen.findByRole("button", { name: /RQ-5/ }));
  const view = within(await screen.findByRole("article", { name: "requirement RQ-5" }));
  expect(view.getByText(/Issue #12 changed since it was imported/)).toBeInTheDocument();
  expect(view.getByText(/Newest first/)).toBeInTheDocument();
  fireEvent.click(view.getByRole("button", { name: "Bring in changes" }));
  await vi.waitFor(() =>
    expect(calls.some((c) => c.method === "POST" && c.path === `${BASE}/RQ-5/source`)).toBe(true),
  );
});

test("A changed issue of started work offers nothing to press", async () => {
  const source = { number: 12, url: "https://github.com/acme/shop/issues/12", branch: "", pr: 0, pr_url: "" };
  const item = requirement({ id: "RQ-5", status: "ticketed", source });
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [item],
      [`${BASE}/RQ-5`]: detail({ ...item, source_change: { text: "x", action: "none" } }),
    },
  });
  await openPlan();
  fireEvent.click(await screen.findByRole("button", { name: /RQ-5/ }));
  const view = within(await screen.findByRole("article", { name: "requirement RQ-5" }));
  expect(view.getByText(/Work on its tickets has started/)).toBeInTheDocument();
  expect(view.queryByRole("button", { name: "Bring in changes" })).toBeNull();
});

test("Import issue shows why the host refused it", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [] as Requirement[],
      [`POST ${BASE}/import`]: {
        status: 409,
        body: { error: { code: "issue_imported", message: "issue #12 is already imported as RQ-3" } },
      },
    },
  });
  await openPlan();
  fireEvent.change(screen.getByLabelText("Issue"), { target: { value: "12" } });
  fireEvent.click(screen.getByRole("button", { name: "Import issue" }));
  expect(await screen.findByText(/already imported as RQ-3/)).toBeInTheDocument();
});
