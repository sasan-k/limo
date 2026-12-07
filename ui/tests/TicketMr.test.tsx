import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Board } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi } from "./harness";

const MR = { number: 51, url: "https://github.com/acme/shop/pull/51", state: "open", kind: "PR" };

const ISSUE = { number: 7, url: "https://github.com/acme/shop/issues/7" };

function withMr(): Board {
  const b = board("review");
  b.tickets[0] = { ...b.tickets[0]!, mr: MR, issue: ISSUE };
  return b;
}

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

async function openBoard(extra: Record<string, unknown> = {}) {
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": withMr(),
      "/api/projects/shop/board/TKT-1": { ...detail(), ticket: withMr().tickets[0]! },
      ...extra,
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  return calls;
}

test("Check MR on an open MR reads it now and says what it found", async () => {
  const calls = await openBoard({
    "POST /api/projects/shop/poll": {
      status: 200,
      body: { merged: [], changes_requested: ["TKT-1"], commented: ["TKT-1"] },
    },
  });
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  fireEvent.click(await panel.findByRole("button", { name: "Check MR" }));
  expect(await panel.findByText("New review comments: Build will fix them.")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST" && c.path === "/api/projects/shop/poll")).toBe(true);
});

test("a ticket with a PR shows a PR chip that opens the PR in a new tab, not the ticket details", async () => {
  const open = vi.fn();
  vi.stubGlobal("open", open);
  await openBoard();
  const chip = within(await screen.findByTestId("ticket-TKT-1")).getByRole("link", { name: /PR #51/ });
  fireEvent.click(chip);
  expect(open).toHaveBeenCalledWith(MR.url, "_blank", "noopener,noreferrer");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(within(screen.getByTestId("ticket-TKT-2")).queryByRole("link")).toBeNull();
});

test("ticket details link to the PR with its state", async () => {
  await openBoard();
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  const link = await panel.findByRole("link", { name: /PR #51 · open/ });
  expect(link).toHaveAttribute("href", MR.url);
  expect(link).toHaveAttribute("target", "_blank");
});

test("a ticket waiting on a human says so in its details, with the ask and what its latest stage said", async () => {
  const run = detail().runs[0]!;
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-1": {
        ...detail(),
        runs: [
          { ...run, id: "r2", agent: "resolver", output: "escalating" },
          { ...run, id: "r1", agent: "build", output: "Build stopped at STEP-8: mypy fails." },
        ],
      },
      "/api/inbox": [
        {
          id: "inc-9",
          project: "shop",
          ticket: "TKT-1",
          kind: "escalation",
          reason: "What should Limo do with TKT-1?",
          created_at: "2026-11-29T05:57:59+00:00",
          link: "https://github.com/acme/shop/issues/48",
        },
      ],
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const hold = within(await screen.findByRole("region", { name: "waiting for you" }));
  expect(hold.getByText("What should Limo do with TKT-1?")).toBeInTheDocument();
  expect(hold.getByText("build")).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "waiting for you" })).toHaveTextContent(
    "Build stopped at STEP-8: mypy fails.",
  );
  expect(hold.getByRole("link", { name: /Open issue/ })).toHaveAttribute(
    "href",
    "https://github.com/acme/shop/issues/48",
  );
});

test("a ticket waiting on no one shows no hold", async () => {
  await openBoard();
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  await screen.findByRole("dialog", { name: "ticket TKT-1" });
  expect(screen.queryByRole("region", { name: "waiting for you" })).toBeNull();
});

test("a ticket's issue shows as a chip on its card and a link in its details", async () => {
  const open = vi.fn();
  vi.stubGlobal("open", open);
  await openBoard();
  const card = within(await screen.findByTestId("ticket-TKT-1"));
  fireEvent.click(card.getByRole("link", { name: "#7" }));
  expect(open).toHaveBeenCalledWith(ISSUE.url, "_blank", "noopener,noreferrer");
  fireEvent.click(screen.getByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  expect(await panel.findByRole("link", { name: /Issue #7/ })).toHaveAttribute("href", ISSUE.url);
});

test("Review feedback typed in the details goes to Build for a fix on the same MR", async () => {
  const calls = await openBoard({
    "POST /api/projects/shop/tickets/TKT-1/review": { status: 200, body: { run: null, reason: "started" } },
  });
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  fireEvent.change(await panel.findByLabelText("Tell Build what to fix on this MR"), {
    target: { value: "Use Decimal for money" },
  });
  fireEvent.click(panel.getByRole("button", { name: "Send to Build" }));
  expect(await panel.findByText("Sent: Build fixes it on this MR.")).toBeInTheDocument();
  const post = calls.find((c) => c.path === "/api/projects/shop/tickets/TKT-1/review");
  expect(post?.body).toEqual({ text: "Use Decimal for money" });
});
