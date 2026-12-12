import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { BoardTicket, CostTotals, InboxItem, Project, Repo } from "@/api/types";

import { card, renderApp, serveApi } from "./harness";

const PROJECT: Project = {
  id: "p1",
  name: "shop",
  git_url: "https://github.com/acme/shop.git",
  host: "github",
  status: "ready",
  default_branch: "main",
  workspace: "/w/shop",
  created_at: "2026-11-20T14:00:00+00:00",
  approval_mode: "auto",
};

function ticket(id: string, requirement: string, status: string): BoardTicket {
  return {
    id,
    title: id,
    requirement,
    status,
    scope: [],
    scenarios: [],
    depends_on: [],
    build_tries: 0,
    plan_tries: 0,
    part_of: "",
  };
}

const TICKETS = [
  ticket("TKT-1", "RQ-1", "done"),
  ticket("TKT-2", "RQ-1", "done"),
  ticket("TKT-3", "RQ-2", "built"),
  ticket("TKT-4", "RQ-2", "todo"),
  ticket("TKT-5", "RQ-2", "abandoned"),
];

const COSTS: CostTotals = {
  per_agent: { build: "2.000000", plan: "0.500000", spec: "0.250000" },
  per_ticket: {},
  per_agent_ticket: [],
  per_requirement: [
    { requirement: "RQ-1", title: "Cart", status: "done", tickets: ["TKT-1", "TKT-2"], cost: "1.500000" },
    {
      requirement: "RQ-2",
      title: "Tax",
      status: "ticketed",
      tickets: ["TKT-3", "TKT-4", "TKT-5"],
      cost: "1.250000",
    },
  ],
  overall: "2.750000",
};

const QUESTION: InboxItem = {
  id: "inc-1",
  project: "shop",
  ticket: "TKT-3",
  kind: "escalation",
  reason: "Should totals include tax?",
  created_at: "2026-11-26T14:05:00+00:00",
  choices: [],
};

const SHOP_REPO: Repo = {
  name: "shop",
  git_url: PROJECT.git_url,
  host: "github",
  default_branch: "main",
  workspace: PROJECT.workspace,
  created_at: PROJECT.created_at,
  primary: true,
};

function serveShop(inbox: InboxItem[] = [QUESTION], repos: Repo[] = [SHOP_REPO]) {
  serveApi({
    current: {
      "/api/projects": [PROJECT],
      "/api/projects/shop/repos": repos,
      "/api/projects/shop/board": { project: "shop", statuses: [], requirements: [], tickets: TICKETS },
      "/api/projects/shop/costs": COSTS,
      "/api/agent-cards": [card({ state: "active", ticket: "TKT-3" }), card({ agent: "plan", ticket: null })],
      "/api/inbox": [...inbox, { ...QUESTION, id: "inc-9", project: "other" }],
    },
  });
}

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

function stat(label: string): string {
  return within(screen.getByTestId(`stat-${label}`)).getByText(
    (_, n) => n?.getAttribute("data-field") === "value",
  ).textContent!;
}

test("FT-30.13 Home lists every repo of the project with its default branch", async () => {
  const web = {
    ...SHOP_REPO,
    name: "web",
    git_url: "git@gitlab.corp.test:team/web.git",
    default_branch: "develop",
    primary: false,
  };
  serveShop([QUESTION], [SHOP_REPO, web]);
  renderApp("Home");
  const repos = within(await screen.findByRole("list", { name: "repos" }));
  await vi.waitFor(() => expect(repos.getAllByRole("listitem")).toHaveLength(2));
  expect(repos.getAllByRole("listitem").map((li) => li.textContent)).toEqual([
    `shop${PROJECT.git_url}main`,
    "webgit@gitlab.corp.test:team/web.gitdevelop",
  ]);
});

test("Board opens first, Home is second; Home shows the project with its headline numbers", async () => {
  serveShop();
  renderApp();
  const nav = within(screen.getByRole("navigation", { name: "pages" })).getAllByRole("button");
  expect(nav.slice(0, 2).map((b) => b.textContent)).toEqual(["Board", "Home"]);
  expect(nav[0]).toHaveAttribute("aria-current", "page");
  fireEvent.click(nav[1]!);
  expect(await screen.findByTestId("home-project")).toHaveTextContent("shop");
  expect(await screen.findByText("main")).toBeInTheDocument();
  await vi.waitFor(() => expect(stat("Tickets")).toBe("4"));
  expect(stat("Done")).toBe("50%");
  await vi.waitFor(() => expect(stat("Spent")).toBe("$2.75"));
  expect(stat("Requirements")).toBe("2");
  expect(stat("Working")).toBe("1");
  await vi.waitFor(() => expect(stat("Needs you")).toBe("1"));
});

test("Home splits tickets by stage and shows each requirement's progress and cost", async () => {
  serveShop();
  renderApp("Home");
  const stages = within(await screen.findByRole("region", { name: "Tickets" }));
  await vi.waitFor(() => expect(stages.getByTestId("stage-done")).toHaveTextContent("250%"));
  expect(stages.getByTestId("stage-progress")).toHaveTextContent("125%");
  expect(stages.getByTestId("stage-todo")).toHaveTextContent("125%");
  expect(stages.getByText("1 abandoned, not counted.")).toBeInTheDocument();
  const rq2 = within(await screen.findByTestId("rq-RQ-2"));
  expect(rq2.getByText("0/2 tickets done")).toBeInTheDocument();
  expect(rq2.getByText("$1.25")).toBeInTheDocument();
  expect(within(screen.getByTestId("rq-RQ-1")).getByText("2/2 tickets done")).toBeInTheDocument();
});

test("Home lists agent activity, cost per agent and what needs you; links open the pages", async () => {
  serveShop();
  renderApp("Home");
  const activity = within(await screen.findByRole("region", { name: "Agent activity" }));
  const rows = await activity.findAllByTestId(/^activity-/);
  expect(rows.map((r) => r.dataset.testid)).toEqual(["activity-build", "activity-plan"]);
  expect(rows[0]).toHaveClass("glow-active");
  expect(within(await screen.findByTestId("agent-cost-build")).getByText("$2.00")).toBeInTheDocument();
  const needs = within(screen.getByRole("region", { name: "Needs you" }));
  expect(await needs.findByText("Should totals include tax?")).toBeInTheDocument();
  expect(needs.queryByTestId("needs-inc-9")).toBeNull();
  fireEvent.click(needs.getByRole("button", { name: "Inbox" }));
  expect(await screen.findAllByTestId("inbox-TKT-3")).toHaveLength(2);
});

test("Home with nothing waiting says so", async () => {
  serveShop([]);
  renderApp("Home");
  expect(await screen.findByText("Nothing waiting for you.")).toBeInTheDocument();
});
