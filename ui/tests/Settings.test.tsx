import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { ModelList } from "@/api/types";

import { renderApp } from "./harness";
import { SHOP, SHOP_REPO, serve } from "./settingsFixtures";

beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

test("FT-1.21 Add project posts the form and lists the new project", async () => {
  const blog = { ...SHOP, id: "p-2", name: "blog", git_url: "https://github.com/acme/blog.git" };
  const { routes, calls } = serve({ "POST /api/projects": { status: 201, body: blog } });
  renderApp("Settings");
  fireEvent.click(await screen.findByRole("button", { name: "Add project" }));
  const form = within(screen.getByRole("form", { name: "Add project" }));
  fireEvent.change(form.getByLabelText("Name"), { target: { value: "blog" } });
  fireEvent.change(form.getByLabelText("Git URL"), { target: { value: blog.git_url } });
  routes.current["/api/projects"] = [SHOP, blog];
  fireEvent.click(form.getByRole("button", { name: "Add project" }));
  expect(await screen.findByRole("region", { name: "Project · blog" })).toBeInTheDocument();
  expect(calls.find((c) => c.method === "POST")?.body).toEqual({
    name: "blog",
    git_url: blog.git_url,
    host: "github",
  });
});

test("FT-1.24 a failed Add shows the engine's reason; Test clears it", async () => {
  const reason = "could not clone the repository: fatal: early EOF";
  serve(
    {
      "POST /api/projects": { status: 502, body: { error: { code: "clone_failed", message: reason } } },
      "POST /api/projects/check": {
        status: 200,
        body: { ok: true, checks: [{ name: "git", ok: true, detail: "git reaches the repo" }] },
      },
    },
    [],
  );
  renderApp("Settings");
  const form = within(await screen.findByRole("form", { name: "Add project" }));
  fireEvent.change(form.getByLabelText("Name"), { target: { value: "blog" } });
  fireEvent.change(form.getByLabelText("Git URL"), { target: { value: "git@github.com:acme/blog.git" } });
  fireEvent.click(form.getByRole("button", { name: "Add project" }));
  expect(await form.findByText(`Add project failed: ${reason}`)).toBeInTheDocument();
  fireEvent.click(form.getByRole("button", { name: "Test" }));
  expect(await form.findByText("git reaches the repo")).toBeInTheDocument();
  expect(form.queryByText(/Add project failed/)).toBeNull();
});

test("FT-1.25 the host follows the Git URL and can still be changed", async () => {
  serve({}, []);
  renderApp("Settings");
  const form = within(await screen.findByRole("form", { name: "Add project" }));
  const url = form.getByLabelText("Git URL");
  const host = form.getByLabelText("Host");
  fireEvent.change(url, { target: { value: "git@gitlab.corp.example.com:team/sub/authz.git" } });
  expect(host).toHaveValue("gitlab");
  fireEvent.change(url, { target: { value: "https://github.com/acme/blog.git" } });
  expect(host).toHaveValue("github");
  fireEvent.change(url, { target: { value: "ssh://git@git.example.org/team/app" } });
  expect(host).toHaveValue("gitlab");
  fireEvent.change(host, { target: { value: "github" } });
  expect(host).toHaveValue("github");
});

test("FT-1.22 with no projects the add form shows at once", async () => {
  serve({}, []);
  renderApp("Settings");
  expect(await screen.findByRole("form", { name: "Add project" })).toBeInTheDocument();
  expect(screen.getByText(/No projects yet/)).toBeInTheDocument();
});

test("FT-1.26 Remove project needs the name typed before it deletes", async () => {
  const { calls } = serve({ "DELETE /api/projects/shop": { status: 200, body: {} } });
  renderApp("Settings");
  const panel = within(await screen.findByRole("region", { name: "Project · shop" }));
  fireEvent.click(panel.getByRole("button", { name: "Remove project" }));
  const confirm = panel.getByRole("button", { name: "Remove shop" });
  expect(confirm).toBeDisabled();
  fireEvent.change(panel.getByLabelText("Type shop to confirm"), { target: { value: "shop" } });
  fireEvent.click(confirm);
  await vi.waitFor(() =>
    expect(calls.filter((c) => c.method === "DELETE").map((c) => c.path)).toEqual(["/api/projects/shop"]),
  );
});

test("FT-1.27 agent models, budgets and engine settings show; budgets save", async () => {
  const { calls } = serve({
    "PUT /api/budgets/defaults": { status: 200, body: { ticket: "12.000000", agent: "5.000000" } },
  });
  renderApp("Settings");
  const agents = within(await screen.findByRole("region", { name: "Agents" }));
  expect(await agents.findByLabelText("plan model")).toHaveValue("claude-opus-5-5");
  const engine = within(screen.getByRole("region", { name: "Engine" }));
  expect(await engine.findByText("glab CLI (every GitLab call runs glab api)")).toBeInTheDocument();
  const budgets = within(screen.getByRole("region", { name: "Budgets" }));
  const ticket = await budgets.findByLabelText("Per ticket ($)");
  expect(ticket).toHaveValue(10);
  fireEvent.change(ticket, { target: { value: "12" } });
  fireEvent.click(budgets.getByRole("button", { name: "Save budgets" }));
  await vi.waitFor(() =>
    expect(calls.filter((c) => c.method === "PUT").map((c) => c.body)).toEqual([{ ticket: 12, agent: 5 }]),
  );
});

test("FT-30.9 Test checks a repo before adding it, then Add repo posts it", async () => {
  const web = { ...SHOP_REPO, name: "web", git_url: "git@github.com:acme/web.git", primary: false };
  const { routes, calls } = serve({
    "POST /api/projects/check": {
      status: 200,
      body: { ok: true, checks: [{ name: "git", ok: true, detail: "git reaches the repo" }] },
    },
    "POST /api/projects/shop/repos": { status: 201, body: web },
  });
  renderApp("Settings");
  const repos = within(await screen.findByRole("region", { name: "Repositories" }));
  fireEvent.click(await repos.findByRole("button", { name: "Add repo" }));
  const form = within(repos.getByRole("form", { name: "Add repo" }));
  fireEvent.change(form.getByLabelText("Name"), { target: { value: "web" } });
  fireEvent.change(form.getByLabelText("Git URL"), { target: { value: web.git_url } });
  fireEvent.click(form.getByRole("button", { name: "Test" }));
  expect(await form.findByText("git reaches the repo")).toBeInTheDocument();
  routes.current["/api/projects/shop/repos"] = [SHOP_REPO, web];
  fireEvent.click(form.getByRole("button", { name: "Add repo" }));
  expect(await repos.findByRole("article", { name: "repo web" })).toBeInTheDocument();
  expect(calls.filter((c) => c.method === "POST").map((c) => [c.path, c.body])).toEqual([
    ["/api/projects/check", { git_url: web.git_url, host: "github" }],
    ["/api/projects/shop/repos", { name: "web", git_url: web.git_url, host: "github" }],
  ]);
  expect(
    within(repos.getByRole("article", { name: "repo shop" })).queryByRole("button", { name: "Remove repo" }),
  ).toBeNull();
});

test("the agent CLI's authentication switches to the API key", async () => {
  const { calls } = serve({
    "PUT /api/agent-cli": { status: 200, body: { cli: "claude", auth: "api_key", api_key_set: true } },
  });
  renderApp("Settings");
  const section = within(await screen.findByRole("region", { name: "Agent CLI" }));
  const auth = await section.findByLabelText("Authentication");
  expect(auth).toHaveValue("login");
  fireEvent.change(auth, { target: { value: "api_key" } });
  expect(await section.findByText(/billed to that account/)).toBeInTheDocument();
  expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ cli: "claude", auth: "api_key" });
});

test("Refresh models lists the gateway's models in every agent's picker", async () => {
  const fetched: ModelList = {
    source: "fetched",
    models: [{ id: "claude-sonnet-4-5", label: "Sonnet 4.5" }],
    base_url: "https://llm.corp.test",
    fetched_at: "2026-12-04T15:00:00+00:00",
  };
  serve({ "POST /api/models/refresh": { status: 200, body: fetched } });
  renderApp("Settings");
  const section = within(await screen.findByRole("region", { name: "Agents" }));
  expect(await section.findByText(/1 built-in models/)).toBeInTheDocument();
  fireEvent.click(section.getByRole("button", { name: "Refresh models" }));
  expect(await section.findByText(/1 models from https:\/\/llm.corp.test/)).toBeInTheDocument();
  const picker = section.getByLabelText("plan model");
  expect(within(picker).getByRole("option", { name: "Sonnet 4.5" })).toBeInTheDocument();
  expect(within(picker).getByRole("option", { name: "claude-opus-5-5 (not listed)" })).toBeInTheDocument();
});
