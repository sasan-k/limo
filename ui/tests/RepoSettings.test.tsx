import { fireEvent, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { SHOP, repo, serve } from "./settingsFixtures";

beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

test("FT-1.23 Test connection lists each check with its detail", async () => {
  serve({
    "/api/projects/shop/repos/shop/connection": {
      ok: false,
      checks: [
        { name: "git", ok: true, detail: "origin answers" },
        { name: "host", ok: true, detail: "github API sees the repo" },
        { name: "push", ok: false, detail: "the token is read-only" },
      ],
    },
  });
  const panel = await repo();
  fireEvent.click(panel.getByRole("button", { name: "Test connection" }));
  const checks = within(await panel.findByRole("list", { name: "connection checks" }));
  expect(checks.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
    "Git remoteok: origin answers",
    "Host APIok: github API sees the repo",
    "Push accessfailed: the token is read-only",
  ]);
});

test("FT-1.24 Sync workspace says how many commits it pulled, or the engine's refusal", async () => {
  const { routes } = serve({
    "POST /api/projects/shop/repos/shop/sync": { status: 200, body: { default_branch: "main", pulled: 2 } },
  });
  const panel = await repo();
  fireEvent.click(panel.getByRole("button", { name: "Sync workspace" }));
  expect(await panel.findByText("Pulled 2 commits from main.")).toBeInTheDocument();
  routes.current["POST /api/projects/shop/repos/shop/sync"] = {
    status: 409,
    body: { error: { code: "workspace_dirty", message: "the workspace has uncommitted changes" } },
  };
  fireEvent.click(panel.getByRole("button", { name: "Sync workspace" }));
  expect(await panel.findByText("the workspace has uncommitted changes")).toBeInTheDocument();
});

test("FT-1.25 Save branch puts the new default branch", async () => {
  const { calls } = serve({
    "PUT /api/projects/shop/repos/shop/default-branch": {
      status: 200,
      body: { ...SHOP, default_branch: "develop" },
    },
  });
  const panel = await repo();
  const save = panel.getByRole("button", { name: "Save branch" });
  expect(save).toBeDisabled();
  fireEvent.change(panel.getByRole("textbox", { name: "Default branch" }), { target: { value: "develop" } });
  fireEvent.click(save);
  await vi.waitFor(() =>
    expect(calls.filter((c) => c.method === "PUT")).toEqual([
      { method: "PUT", path: "/api/projects/shop/repos/shop/default-branch", body: { branch: "develop" } },
    ]),
  );
});

test("FT-1.30 Save author sets the repo's commit author; Use my git config drops it", async () => {
  const author = "/api/projects/shop/repos/shop/commit-author";
  const { calls } = serve({
    [`PUT ${author}`]: { status: 200, body: { name: "Sam Doe", email: "sam@corp.example", scope: "repo" } },
  });
  const panel = await repo();
  expect(await panel.findByText(/From your git config/)).toBeInTheDocument();
  expect(panel.getByRole("textbox", { name: "Commit author name" })).toHaveValue("Dev");
  expect(panel.queryByRole("button", { name: "Use my git config" })).toBeNull();
  fireEvent.change(panel.getByRole("textbox", { name: "Commit author name" }), {
    target: { value: "Sam Doe" },
  });
  fireEvent.change(panel.getByRole("textbox", { name: "Commit author email" }), {
    target: { value: "sam@corp.example" },
  });
  fireEvent.click(panel.getByRole("button", { name: "Save author" }));
  expect(await panel.findByText(/Set for this repo/)).toBeInTheDocument();
  expect(panel.getByRole("button", { name: "Save author" })).toBeDisabled();
  fireEvent.click(panel.getByRole("button", { name: "Use my git config" }));
  await vi.waitFor(() =>
    expect(calls.filter((c) => c.method === "PUT")).toEqual([
      { method: "PUT", path: author, body: { name: "Sam Doe", email: "sam@corp.example" } },
      { method: "PUT", path: author, body: { name: "", email: "" } },
    ]),
  );
});

test("Save reviewers sets the logins asked to review this repo's MRs", async () => {
  const path = "/api/projects/shop/repos/shop/reviewers";
  const { calls } = serve({
    [`PUT ${path}`]: { status: 200, body: { reviewers: ["proxima", "sam"] } },
  });
  const panel = await repo();
  const input = await panel.findByRole("textbox", { name: "Reviewers" });
  fireEvent.change(input, { target: { value: "@proxima, sam" } });
  fireEvent.click(panel.getByRole("button", { name: "Save reviewers" }));
  await vi.waitFor(() =>
    expect(calls.filter((c) => c.method === "PUT")).toEqual([
      { method: "PUT", path, body: { reviewers: ["proxima", "sam"] } },
    ]),
  );
  await vi.waitFor(() =>
    expect(panel.getByRole("textbox", { name: "Reviewers" })).toHaveValue("@proxima, @sam"),
  );
});

test("Save MR labels sets the labels put on this repo's MRs, split on commas only", async () => {
  const path = "/api/projects/shop/repos/shop/labels";
  const { calls } = serve({
    [`PUT ${path}`]: { status: 200, body: { labels: ["team::authz", "needs review"] } },
  });
  const panel = await repo();
  const input = await panel.findByRole("textbox", { name: "MR labels" });
  fireEvent.change(input, { target: { value: "team::authz, needs review ," } });
  fireEvent.click(panel.getByRole("button", { name: "Save mr labels" }));
  await vi.waitFor(() =>
    expect(calls.filter((c) => c.method === "PUT")).toEqual([
      { method: "PUT", path, body: { labels: ["team::authz", "needs review"] } },
    ]),
  );
});

test("Auto-merge switch turns auto-merge on for this repo's MRs", async () => {
  const path = "/api/projects/shop/repos/shop/auto-merge";
  const { calls } = serve({ [`PUT ${path}`]: { status: 200, body: { auto_merge: true } } });
  const panel = await repo();
  const button = await panel.findByRole("button", { name: "Auto-merge: Off" });
  await vi.waitFor(() => expect(button).toBeEnabled());
  fireEvent.click(button);
  await vi.waitFor(() =>
    expect(calls.filter((c) => c.method === "PUT")).toEqual([
      { method: "PUT", path, body: { auto_merge: true } },
    ]),
  );
  expect(await panel.findByRole("button", { name: "Auto-merge: On" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});
