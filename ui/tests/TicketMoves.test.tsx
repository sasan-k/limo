import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Board, TicketMove } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { openTab, renderApp, serveApi } from "./harness";

const BACK: TicketMove = {
  at: "2026-12-06T15:00:00+00:00",
  from_status: "blocked",
  to_status: "todo",
  by: "limo",
  run_id: null,
  reason: "You approved the resolver's suggestion: re-plan (split CartTotal)",
};

const BUILT: TicketMove = {
  at: "2026-12-06T14:00:00+00:00",
  from_status: "planned",
  to_status: "built",
  by: "build",
  run_id: "r1",
  reason: "The build run finished and moved it",
};

beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

function withMove(move: TicketMove): Board {
  const b = board("todo");
  b.tickets[0] = { ...b.tickets[0]!, moved: move };
  return b;
}

function open(b: Board, moves: TicketMove[]) {
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": b,
      "/api/projects/shop/board/TKT-1": { ...detail(), ticket: b.tickets[0]!, moves },
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
}

test("a card moved back to an earlier column says why", async () => {
  open(withMove(BACK), [BACK]);
  const card = within(await screen.findByTestId("ticket-TKT-1"));
  expect(card.getByText(BACK.reason)).toBeInTheDocument();
});

test("a card moved forward shows no reason line", async () => {
  open(withMove(BUILT), [BUILT]);
  const card = within(await screen.findByTestId("ticket-TKT-1"));
  expect(card.queryByText(BUILT.reason)).toBeNull();
});

test("ticket details list every move, newest first, with who and why", async () => {
  open(withMove(BACK), [BACK, BUILT]);
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  await openTab(panel, /^History$/);
  const history = within(await panel.findByRole("region", { name: "history" }));
  const moves = history.getAllByRole("listitem");
  expect(moves[0]).toHaveTextContent("blocked → todo");
  expect(moves[0]).toHaveTextContent("Limo");
  expect(moves[0]).toHaveTextContent(BACK.reason);
  expect(moves[1]).toHaveTextContent("planned → built");
  expect(moves[1]).toHaveTextContent("build run");
});
