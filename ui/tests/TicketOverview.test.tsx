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

test("the overview shows total cost, review rounds against the limit, tries and where the ticket stands", async () => {
  const panel = await openTicket(inReview());
  const overview = within(await panel.findByRole("region", { name: "overview" }));
  expect(within(overview.getByTestId("tile-cost")).getByText("$2.00")).toBeInTheDocument();
  const rounds = overview.getByTestId("tile-review-rounds");
  expect(rounds).toHaveTextContent("4 / 5");
  expect(rounds.className).toContain("tone-warning"); // one round from the limit
  expect(overview.getByTestId("tile-tries")).toHaveTextContent("0 · 2");
  expect(overview.getByTestId("ticket-health")).toHaveTextContent("Waiting on reviewers");
  expect(calls.some((c) => c.path.endsWith("/docs"))).toBe(false); // spec, scenarios, plan load on demand
  expect(calls.some((c) => c.path.endsWith("/TKT-1?docs=false"))).toBe(true);
});

test("the back and forth lists runs and the move that sent the ticket back", async () => {
  const panel = await openTicket(inReview());
  const loop = within(await panel.findByRole("region", { name: "back and forth" }));
  expect(loop.getByText("1 time sent back")).toBeInTheDocument();
  expect(loop.getAllByText("Build #2").length).toBeGreaterThan(0);
  expect(loop.getByText("New review comments on PR #51")).toBeInTheDocument();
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
  expect(ticketHealth(d, item, false, at)).toMatchObject({ label: "Waiting on you", text: "Retry?" });
});
