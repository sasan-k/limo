import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { InboxItem, Requirement, RequirementDetail, SpecRun } from "@/api/types";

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

const SPEC_RUN: SpecRun = {
  run: {
    id: "run-1",
    project: "shop",
    agent: "spec",
    requirement: "RQ-2",
    ticket: null,
    status: "succeeded",
    attempt: 1,
    model: "claude-sonnet-5-5",
    output: null,
    error: null,
    created_at: "2026-11-27T10:01:00+00:00",
    finished_at: "2026-11-27T10:02:00+00:00",
    tokens: { input: 1000, output: 200, cache_read: 0, cache_write: 0 },
    cost: "0.012000",
  },
  calls: [
    {
      seq: 0,
      name: "preload",
      target: "work/requirements/RQ-2/request.md",
      status: "ok",
      summary: "1 lines",
    },
    { seq: 0, name: "preload", target: "context/INDEX.md", status: "ok", summary: "20 lines" },
    { seq: 1, name: "read_file", target: "context/api.md", status: "ok", summary: "# API" },
    {
      seq: 2,
      name: "read_file",
      target: "src/cart.py",
      status: "rejected",
      summary: "read not allowed",
    },
  ],
};

function detail(overrides: Partial<RequirementDetail> = {}): RequirementDetail {
  return {
    ...requirement(),
    body: "Show tax on the cart.\n",
    files: [{ path: "map.yaml", content: "requirement: RQ-2\ntickets:\n" }],
    runs: [SPEC_RUN],
    revisable: false,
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

test("Plan lists requirement documents and shows what spec loaded for one", async () => {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [requirement(), requirement({ id: "RQ-3", title: "Dark mode", status: "new" })],
      [`${BASE}/RQ-2`]: detail(),
    },
  });
  await openPlan();
  const list = within(await screen.findByRole("list", { name: "requirements" }));
  expect(list.getByText("Dark mode")).toBeInTheDocument();
  fireEvent.click(list.getByText("Tax on the cart"));
  const view = within(await screen.findByRole("article", { name: "requirement RQ-2" }));
  expect(view.getByText("Show tax on the cart.")).toBeInTheDocument();
  expect(view.getByText("map.yaml")).toBeInTheDocument();
  expect(view.queryByRole("button", { name: "Create tickets" })).toBeNull();
  const preloaded = within(view.getByRole("list", { name: "preloaded files" }));
  expect(preloaded.getByText("work/requirements/RQ-2/request.md")).toBeInTheDocument();
  expect(preloaded.getByText("context/INDEX.md")).toBeInTheDocument();
  expect(view.getByText("context/api.md")).toBeInTheDocument();
  expect(view.getByText("rejected")).toBeInTheDocument();
  expect(view.getByText("1,200 tokens")).toBeInTheDocument();
  expect(view.getByText("$0.01")).toBeInTheDocument();
});

test("Intake saves the pasted body as a new requirement and opens it", async () => {
  const routes = {
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [] as Requirement[],
      [`POST ${BASE}`]: {
        status: 201,
        body: requirement({ id: "RQ-4", title: "Bulk import", status: "new" }),
      },
      [`${BASE}/RQ-4`]: detail({ ...requirement({ id: "RQ-4", status: "new" }), files: [], runs: [] }),
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await openPlan();
  const save = screen.getByRole("button", { name: "Save" });
  expect(save).toBeDisabled();
  fireEvent.change(screen.getByLabelText("New requirements"), {
    target: { value: "Bulk import\nand a bug" },
  });
  routes.current[BASE] = [requirement({ id: "RQ-4", title: "Bulk import", status: "new" })];
  fireEvent.click(save);
  const view = within(await screen.findByRole("article", { name: "requirement RQ-4" }));
  expect(view.getByRole("button", { name: "Create tickets" })).toBeInTheDocument();
  expect(calls.find((c) => c.method === "POST")).toEqual({
    method: "POST",
    path: BASE,
    body: { body: "Bulk import\nand a bug" },
  });
});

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

test("Create tickets starts spec for a new requirement; a failed one offers a retry", async () => {
  const routes = {
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [requirement({ status: "failed", error: "map-check: FAIL TKT-4: no scenarios" })],
      [`${BASE}/RQ-2`]: detail({ status: "failed", error: "map-check: FAIL TKT-4: no scenarios" }),
      [`POST ${BASE}/RQ-2/spec`]: { status: 202, body: {} },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await openPlan();
  fireEvent.click(await screen.findByText("Tax on the cart"));
  const view = within(await screen.findByRole("article", { name: "requirement RQ-2" }));
  expect(view.getByText("map-check: FAIL TKT-4: no scenarios")).toBeInTheDocument();
  fireEvent.click(view.getByRole("button", { name: "Retry create tickets" }));
  await vi.waitFor(() =>
    expect(calls.some((c) => c.method === "POST" && c.path === `${BASE}/RQ-2/spec`)).toBe(true),
  );
});

test("A spec question in the inbox takes a typed answer", async () => {
  const question: InboxItem = {
    id: "q.shop.RQ-2.Q-1",
    project: "shop",
    requirement: "RQ-2",
    question: "Q-1",
    kind: "question",
    reason: "Which currency?",
    detail: "A: EUR · B: USD",
    created_at: "2026-11-27T10:00:00+00:00",
    choices: [],
  };
  const calls = serveApi({
    current: {
      "/api/inbox": [question],
      "POST /api/inbox/q.shop.RQ-2.Q-1/continue": { status: 200, body: { run: null, reason: "answered" } },
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Inbox" }));
  const entry = within(await screen.findByTestId("inbox-Q-1"));
  expect(entry.getByText("Q-1 of RQ-2")).toBeInTheDocument();
  expect(entry.getByText("A: EUR · B: USD")).toBeInTheDocument();
  fireEvent.change(entry.getByLabelText("Answer"), { target: { value: "EUR" } });
  fireEvent.click(entry.getByRole("button", { name: "Continue" }));
  await vi.waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ response: "EUR" }));
});

test("A ticketed requirement on its branch offers Create MR and says its tickets wait for the merge", async () => {
  const review = {
    branch: "limo/RQ-2",
    pushed: true,
    error: null,
    state: "open",
    mr_number: null,
    mr_url: null,
  };
  const routes = {
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: [requirement({ review })],
      [`${BASE}/RQ-2`]: detail({ review }),
      [`POST ${BASE}/RQ-2/mr`]: { status: 200, body: requirement({ review }) },
    } as Record<string, unknown>,
  };
  const calls = serveApi(routes);
  await openPlan();
  fireEvent.click(
    within(await screen.findByRole("list", { name: "requirements" })).getByText("Tax on the cart"),
  );
  const view = within(await screen.findByRole("article", { name: "requirement RQ-2" }));
  expect(view.getByText(/On branch/)).toHaveTextContent("On branch limo/RQ-2, not on the default branch yet");
  expect(view.getByText("Its tickets are planned once this MR is merged.")).toBeInTheDocument();
  routes.current[`${BASE}/RQ-2`] = detail({
    review: { ...review, mr_number: 3, mr_url: "https://host.example/mr/3" },
  });
  fireEvent.click(view.getByRole("button", { name: "Create MR" }));
  expect(await view.findByRole("link", { name: /MR #3/ })).toHaveAttribute(
    "href",
    "https://host.example/mr/3",
  );
  expect(calls.some((c) => c.method === "POST" && c.path === `${BASE}/RQ-2/mr`)).toBe(true);
});
