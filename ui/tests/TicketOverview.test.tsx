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
  expect(calls.some((c) => c.path.endsWith("/docs"))).toBe(false); // spec, scenarios, plan load on demand
  expect(calls.some((c) => c.path.endsWith("/TKT-1?docs=false"))).toBe(true);
});

test("turns list every run newest first; a turn opens to why, outcome and numbers", async () => {
  const panel = await openTicket(inReview());
  const list = within(await panel.findByRole("region", { name: "turns" }));
  const rows = list
    .getAllByRole("button", { expanded: true })
    .concat(list.getAllByRole("button", { expanded: false }));
  expect(rows.map((r) => r.textContent)).toEqual(
    expect.arrayContaining([expect.stringContaining("Build 2"), expect.stringContaining("Plan 1")]),
  );
  const open = within(list.getByTestId("turn-detail")); // the newest, Build 2
  expect(open.getByText("Why")).toBeInTheDocument();
  expect(open.getByText("$1.00")).toBeInTheDocument();
  fireEvent.click(list.getByRole("button", { name: /Plan 1/ }));
  expect(list.getAllByTestId("turn-detail")).toHaveLength(2);
  expect(list.getByText("The ticket was picked up from To do")).toBeInTheDocument();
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
