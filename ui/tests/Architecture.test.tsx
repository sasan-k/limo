import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { ArchitectureOverview, ContextVersion } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const BASE = "/api/projects/shop/architecture";
const ADR = "context/adr/ADR-1.md";

function overview(overrides: Partial<ArchitectureOverview> = {}): ArchitectureOverview {
  return {
    branch: "main",
    base: "main",
    review: null,
    feedback: [],
    todos: [],
    files: [
      { path: "context/INDEX.md", group: "snapshot", status: null },
      { path: "context/code-rules.md", group: "rules", status: null },
      { path: ADR, group: "decisions", status: "proposed" },
      { path: "context/questions.md", group: "questions", status: null },
    ],
    runs: [],
    blocked: null,
    unpushed: 0,
    ...overrides,
  };
}

const HISTORY: ContextVersion[] = [
  { version: "a1b2c3d4e5", saved_at: "2026-11-27T10:00:00+00:00", message: "architecture: refresh" },
  { version: "f6e5d4c3b2", saved_at: "2026-11-26T10:00:00+00:00", message: "TKT-4: Tax is shown" },
];

function q(path: string, extra: Record<string, string> = {}): string {
  return new URLSearchParams({ path, ...extra }).toString();
}

function routes(data: ArchitectureOverview): { current: Record<string, unknown> } {
  return {
    current: {
      "/api/projects": [{ name: "shop" }],
      [BASE]: data,
      [`${BASE}/file?${q("context/INDEX.md")}`]: { path: "context/INDEX.md", content: "# Shop index\n" },
      [`${BASE}/file?${q(ADR)}`]: { path: ADR, content: "# ADR-1: FastAPI\n" },
      [`${BASE}/history?${q(ADR)}`]: HISTORY,
      [`${BASE}/diff?${q(ADR, { version: "a1b2c3d4e5" })}`]: {
        version: "a1b2c3d4e5",
        diff: "@@ -1 +1 @@\n-# ADR-1: Flask\n+# ADR-1: FastAPI\n",
      },
      [`POST ${BASE}/runs`]: { status: 202, body: {} },
      [`POST ${BASE}/push`]: { status: 200, body: overview() },
    },
  };
}

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

async function openArchitecture(): Promise<void> {
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Architecture" }));
  await screen.findByRole("navigation", { name: "context files" });
}

test("Architecture lists context files by group and shows the first one", async () => {
  serveApi(routes(overview()));
  await openArchitecture();
  const files = within(screen.getByRole("navigation", { name: "context files" }));
  expect(within(files.getByRole("region", { name: "Rules" })).getByText("code-rules.md")).toBeInTheDocument();
  const decisions = within(files.getByRole("region", { name: "Decisions" }));
  expect(decisions.getByText("proposed")).toHaveAttribute("data-tone", "info");
  expect(await screen.findByText("Shop index")).toHaveAttribute("data-kind", "heading");
});

test("History lists every version of a file and shows what one changed", async () => {
  serveApi(routes(overview()));
  await openArchitecture();
  fireEvent.click(screen.getByRole("button", { name: /ADR-1\.md/ }));
  const doc = within(await screen.findByRole("article", { name: ADR }));
  expect(await doc.findByText(": FastAPI")).toHaveAttribute("data-kind", "heading");
  fireEvent.click(doc.getByRole("button", { name: "History" }));
  expect(await doc.findByText("TKT-4: Tax is shown")).toBeInTheDocument();
  fireEvent.click(doc.getByText("architecture: refresh"));
  const changes = within(await doc.findByLabelText("changes in a1b2c3d"));
  expect(changes.getByText("+# ADR-1: FastAPI")).toHaveClass("text-tone-success-fg");
  expect(changes.getByText("-# ADR-1: Flask")).toHaveClass("text-tone-danger-fg");
});

test("The three buttons start architecture runs; Init new sends the chosen stack", async () => {
  const calls = serveApi(routes(overview()));
  await openArchitecture();
  const posts = () => calls.filter((c) => c.method === "POST");
  fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Init existing" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Init existing" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Init new" })).toBeEnabled());
  fireEvent.click(screen.getByRole("button", { name: "Init new" }));
  fireEvent.change(screen.getByLabelText(/Chosen stack/), { target: { value: " Go + Postgres " } });
  fireEvent.click(screen.getByRole("button", { name: "Start init new" }));
  await waitFor(() => expect(posts()).toHaveLength(3));
  expect(calls.filter((c) => c.method === "POST").map((c) => c.body)).toEqual([
    { mode: "refresh" },
    { mode: "init-existing" },
    { mode: "init-new", stack: "Go + Postgres" },
  ]);
});

test("While blocked the buttons are disabled and say why", async () => {
  serveApi(routes(overview({ blocked: "a run is in progress" })));
  await openArchitecture();
  expect(screen.getByRole("button", { name: "Refresh" })).toBeDisabled();
  expect(screen.getByText(/a run is in progress/)).toBeInTheDocument();
});

test("Unpushed context commits offer Push again", async () => {
  const blocked = "context changes are not pushed yet; push them first";
  const calls = serveApi(routes(overview({ blocked, unpushed: 1 })));
  await openArchitecture();
  expect(screen.getByText(/1 context commit\(s\) on main are not pushed yet/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Push again" }));
  await waitFor(() => expect(calls.some((c) => c.path === `${BASE}/push`)).toBe(true));
});

const REVIEW = {
  branch: "limo/architecture-1",
  pushed: true,
  error: null,
  state: "open",
  mr_number: null,
  mr_url: null,
};

test("Context on the architecture branch offers Create MR; an open MR shows its link", async () => {
  const r = routes(overview({ branch: REVIEW.branch, review: REVIEW }));
  r.current[`POST ${BASE}/mr`] = { status: 200, body: overview() };
  const calls = serveApi(r);
  await openArchitecture();
  expect(screen.getByText(/not on main yet: create its MR/)).toBeInTheDocument();
  expect(screen.getByText(/Plan and the other agents read main's context/)).toBeInTheDocument();
  r.current[BASE] = overview({
    branch: REVIEW.branch,
    review: { ...REVIEW, mr_number: 7, mr_url: "https://host.example/mr/7" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create MR" }));
  await waitFor(() => expect(calls.some((c) => c.path === `${BASE}/mr` && c.method === "POST")).toBe(true));
  r.current[BASE] = overview({
    branch: REVIEW.branch,
    review: { ...REVIEW, mr_number: 7, mr_url: "https://host.example/mr/7" },
  });
  r.current[`POST ${BASE}/mr`] = { status: 200, body: r.current[BASE] };
  await waitFor(() =>
    expect(screen.getByRole("link", { name: /MR #7/ })).toHaveAttribute("href", "https://host.example/mr/7"),
  );
  expect(screen.queryByRole("button", { name: "Create MR" })).not.toBeInTheDocument();
  expect(calls.some((c) => c.path === `${BASE}/mr` && c.method === "POST")).toBe(true);
});

test("A failed push of the architecture branch offers Push again", async () => {
  const review = { ...REVIEW, pushed: false, error: "protected branch" };
  const calls = serveApi(routes(overview({ unpushed: 1, review })));
  await openArchitecture();
  expect(screen.getByText(/failed: protected branch/)).toHaveTextContent(
    "Push to limo/architecture-1 failed: protected branch",
  );
  expect(screen.queryByText(/context commit\(s\)/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Push again" }));
  await waitFor(() => expect(calls.some((c) => c.path === `${BASE}/push`)).toBe(true));
});

test("No context/ yet points to the init buttons", async () => {
  serveApi(routes(overview({ files: [] })));
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Architecture" }));
  expect(await screen.findByText(/No context\/ on main yet/)).toBeInTheDocument();
});

test("FT-30.10 a multi-repo project picks which repo's context/ to show", async () => {
  const r = routes(overview());
  r.current["/api/projects/shop/repos"] = [{ name: "shop" }, { name: "web" }];
  r.current[`${BASE}?repo=web`] = overview({
    files: [{ path: "context/stack.md", group: "snapshot", status: null }],
  });
  r.current[`${BASE}/file?${q("context/stack.md", { repo: "web" })}`] = {
    path: "context/stack.md",
    content: "# Web stack\n",
  };
  serveApi(r);
  await openArchitecture();
  expect(await screen.findByText("Shop index")).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Repo"), { target: { value: "web" } });
  expect(await screen.findByText("Web stack")).toBeInTheDocument();
});

test("Apply feedback sends the MR comments' fix run with what was typed", async () => {
  const review = { ...REVIEW, mr_number: 7, mr_url: "https://host.example/mr/7" };
  const calls = serveApi(
    routes(
      overview({
        branch: REVIEW.branch,
        review,
        feedback: [{ id: "n1", body: "layout.md: split per module" }],
      }),
    ),
  );
  await openArchitecture();
  const panel = within(screen.getByRole("region", { name: "review feedback" }));
  expect(panel.getByText("layout.md: split per module")).toBeInTheDocument();
  fireEvent.change(panel.getByLabelText(/Your feedback/), { target: { value: " Keep INDEX short " } });
  fireEvent.click(panel.getByRole("button", { name: "Apply feedback" }));
  await waitFor(() =>
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      mode: "revise",
      feedback: "Keep INDEX short",
    }),
  );
});

test("Apply feedback waits for a comment or typed feedback, and needs a pushed open branch", async () => {
  const r = routes(overview({ branch: REVIEW.branch, review: REVIEW }));
  serveApi(r);
  await openArchitecture();
  const panel = within(screen.getByRole("region", { name: "review feedback" }));
  expect(panel.getByText("No new comments on the MR.")).toBeInTheDocument();
  const apply = panel.getByRole("button", { name: "Apply feedback" });
  expect(apply).toBeDisabled();
  fireEvent.change(panel.getByLabelText(/Your feedback/), { target: { value: "stack.md: Python 3.12" } });
  expect(apply).toBeEnabled();
});

test("No review feedback panel before the branch is pushed", async () => {
  serveApi(routes(overview({ review: { ...REVIEW, pushed: false } })));
  await openArchitecture();
  expect(screen.queryByRole("region", { name: "review feedback" })).not.toBeInTheDocument();
});

test("Needs you lists what a feedback run left for the human; Done clears it", async () => {
  const r = routes(
    overview({ branch: REVIEW.branch, review: REVIEW, todos: [{ id: "t1", body: "Decide the Keto docs" }] }),
  );
  r.current["POST /api/inbox/t1/continue"] = { status: 200, body: { run: null, reason: "done" } };
  const calls = serveApi(r);
  await openArchitecture();
  const panel = within(screen.getByRole("region", { name: "needs you" }));
  expect(panel.getByText("Decide the Keto docs")).toBeInTheDocument();
  r.current[BASE] = overview({ branch: REVIEW.branch, review: REVIEW });
  fireEvent.click(panel.getByRole("button", { name: "Done" }));
  await waitFor(() => expect(calls.some((c) => c.path === "/api/inbox/t1/continue")).toBe(true));
  await waitFor(() => expect(screen.queryByRole("region", { name: "needs you" })).not.toBeInTheDocument());
});
