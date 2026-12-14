import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { InboxItem, TicketDetail } from "@/api/types";
import { STUCK_S, ticketHealth } from "@/lib/ticketHealth";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi } from "./harness";

let calls: ReturnType<typeof serveApi> = [];

beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

const MR = {
  number: 51,
  url: "https://github.com/acme/shop/pull/51",
  state: "open",
  kind: "PR",
  approved: false,
  auto_merge: "off",
  auto_merge_error: "",
};

function inReview(): TicketDetail {
  const d = detail();
  const run = d.runs[0]!;
  return {
    ...d,
    ticket: { ...board("review").tickets[0]!, mr: MR, build_tries: 2 },
    review_rounds: 4,
    review_round_limit: 5,
    runs: [
      {
        ...run,
        id: "r3",
        agent: "build",
        attempt: 2,
        cost: "1.000000",
        created_at: "2026-11-26T15:00:00+00:00",
      },
      { ...run, id: "r2", agent: "build", cost: "0.600000", created_at: "2026-11-26T14:20:00+00:00" },
      run,
    ],
    moves: [
      {
        at: "2026-11-26T14:50:00+00:00",
        from_status: "review",
        to_status: "built",
        by: "limo",
        run_id: null,
        reason: "New review comments on PR #51",
      },
    ],
  };
}

async function openTicket(d: TicketDetail) {
  calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board(d.ticket.status),
      "/api/projects/shop/board/TKT-1": d,
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  return within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
}

test("the overview is plain text: big cost and tokens, then one quiet line of counts", async () => {
  const panel = await openTicket(inReview());
  const overview = within(await panel.findByRole("region", { name: "overview" }));
  expect(overview.getByTestId("ticket-cost")).toHaveTextContent("$2.00");
  expect(overview.getByTestId("ticket-numbers")).toHaveTextContent(
    /3 turns · review rounds 4 of 5 · built 2×/,
  );
  expect(overview.getByTestId("ticket-health")).toHaveTextContent("Waiting on reviewers");
  expect(overview.queryByTestId("tile-cost")).toBeNull();
  expect(calls.some((c) => c.path.endsWith("/TKT-1?docs=false"))).toBe(true);
});

test("the overview says when the MR was last checked and what that check decided", async () => {
  const at = new Date(Date.now() - 3 * 3600_000).toISOString();
  const last = new Date(Date.now() - 2 * 60_000).toISOString();
  const check = { number: 51, at, last_at: last, tries: 34, kind: "check" as const };
  const text = "Nothing to do: pipeline passed; waiting for approval";
  const event = { ...check, tries: 1, kind: "event" as const, text: "Asked for a review" };
  const panel = await openTicket({ ...inReview(), merge_log: [{ ...check, text }, event] });
  const line = (await panel.findByRole("region", { name: "overview" })).querySelector(
    '[data-field="last-check"]',
  );
  expect(line).toHaveTextContent(
    `Last MR check 2 minutes ago: ${text} (the same on 34 checks since 3 hours ago)`,
  );
});

test("the overview says what the latest check decided about the resolver", async () => {
  const at = new Date(Date.now() - 60_000).toISOString();
  const watch = "Not handed: triage is off (Settings › Agents › Triage)";
  const panel = await openTicket({ ...inReview(), resolver_watch: watch, resolver_watch_at: at });
  const line = (await panel.findByRole("region", { name: "overview" })).querySelector(
    '[data-field="resolver-watch"]',
  );
  expect(line).toHaveTextContent(`Resolver (1 minute ago): ${watch}`);
});

test("turns are steps in order; pressing one shows what happened in it below", async () => {
  const panel = await openTicket(inReview());
  const list = within(await panel.findByRole("region", { name: "turns" }));
  const steps = within(list.getByRole("list", { name: "steps in order" })).getAllByRole("button");
  const names = steps.map((b) => b.getAttribute("aria-label")?.split(" ")[0]);
  expect(names).toEqual(["Ticketed", "Plan", "Build", "Review", "Build", "PR"]);
  const times = steps.map((b) => within(b).getByTestId("step-time").textContent);
  expect(times.slice(0, 5).every((t) => /^\d+ (second|minute|hour|day)s? ago$/.test(t ?? ""))).toBe(true);
  expect(times[5]).toBe("—");
  expect(within(steps[0]!).getByTestId("step-time")).toHaveAttribute("title", "2026-11-26 09:05 EST");
  const costs = steps.map((b) => within(b).queryByTestId("step-cost")?.textContent ?? null);
  expect(costs.filter((c) => c !== null)).toHaveLength(3); // only runs spend: each shows its dollars
  expect(costs[0]).toBeNull();
  expect(costs[4]).toBe("$1.00");
  expect(steps[5]).toHaveAttribute("aria-pressed", "true"); // the latest starts shown
  expect(within(list.getByTestId("turn-detail")).getByTestId("step-headline")).toHaveTextContent(
    "Opened PR #51 · waiting for approval",
  );
  fireEvent.click(steps[4]!);
  const shown = within(list.getByTestId("turn-detail"));
  expect(shown.getByText("Why")).toBeInTheDocument();
  expect(shown.getAllByText("$1.00").length).toBeGreaterThan(0);
  fireEvent.click(steps[1]!);
  expect(list.getAllByTestId("turn-detail")).toHaveLength(1);
  expect(list.getByText("The ticket was picked up from To do")).toBeInTheDocument();
  fireEvent.click(steps[0]!);
  expect(list.getByText("Requirement")).toBeInTheDocument(); // Ticketed: its facts, spec and scenarios
});

test("health: an agent at work, a person to answer, or quiet for too long", () => {
  const d = detail();
  const at = Date.parse(d.runs[0]!.finished_at!);
  expect(ticketHealth(d, undefined, false, at + 60_000).label).toBe("Moving");
  expect(ticketHealth(d, undefined, false, at + STUCK_S * 1000).label).toBe("Stuck?");
  const running = { ...d, runs: [{ ...d.runs[0]!, status: "running" as const }] };
  expect(ticketHealth(running, undefined, false, at).text).toBe("Plan is running");
  const item = {
    id: "i",
    project: "shop",
    ticket: "TKT-1",
    kind: "escalation",
    reason: "Retry?",
    created_at: "",
  } as unknown as InboxItem;
  expect(ticketHealth(d, item, false, at)).toMatchObject({
    label: "Waiting on you",
    text: "The resolver needs your decision: see below",
  });
});

test("actions sit in a ⋯ menu beside the title; Escape closes the menu, not the details", async () => {
  const panel = await openTicket(inReview());
  fireEvent.click(await panel.findByRole("button", { name: "Ticket actions" }));
  const menu = within(panel.getByRole("menu", { name: "Ticket actions" }));
  expect(menu.getAllByRole("menuitem").map((i) => i.textContent)).toEqual([
    "Check MR",
    "Fix on MR…",
    "What happened?",
    "Troubleshoot",
    "Summarize",
  ]);
  fireEvent.keyDown(menu.getByRole("menuitem", { name: "Check MR" }), { key: "Escape" });
  expect(panel.queryByRole("menu")).toBeNull();
  expect(screen.getByRole("dialog", { name: "ticket TKT-1" })).toBeInTheDocument();
});
