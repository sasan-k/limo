import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { Board } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi, pickAction } from "./harness";

const MR = {
  number: 51,
  url: "https://github.com/acme/shop/pull/51",
  state: "open",
  kind: "PR",
  approved: false,
  auto_merge: "off",
  auto_merge_error: "",
};

const ISSUE = { number: 7, url: "https://github.com/acme/shop/issues/7" };

function withMr(mr: Partial<typeof MR> = {}): Board {
  const b = board("review");
  b.tickets[0] = { ...b.tickets[0]!, mr: { ...MR, ...mr }, issue: ISSUE };
  return b;
}

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

async function openBoard(extra: Record<string, unknown> = {}, mr: Partial<typeof MR> = {}) {
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": withMr(mr),
      "/api/projects/shop/board/TKT-1": { ...detail(), ticket: withMr(mr).tickets[0]! },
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
  await pickAction(panel, /^Check MR$/);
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

/** An escalation and a fix pass's ❓ item, both on TKT-1. */
const WAITING = [
  {
    id: "inc-9",
    project: "shop",
    ticket: "TKT-1",
    kind: "escalation",
    reason: "What should Limo do with TKT-1?",
    created_at: "2026-11-29T05:57:59+00:00",
    link: "https://github.com/acme/shop/issues/48",
  },
  {
    id: "todo-1",
    project: "shop",
    ticket: "TKT-1",
    kind: "todo",
    reason: '2. "edit the MR title" → the agent cannot change MR metadata from the worktree',
    created_at: "2026-11-29T06:00:00+00:00",
    link: "https://github.com/acme/shop/pull/51",
  },
];

test("a ticket waiting on you says so once, short: what is asked and where to answer; a to-do has Done", async () => {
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
      "/api/inbox": WAITING,
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const hold = within(await screen.findByRole("region", { name: "waiting for you" }));
  expect(hold.getByText("What should Limo do with TKT-1?")).toBeInTheDocument();
  expect(hold.getByText("edit the MR title")).toBeInTheDocument();
  expect(hold.getByText("the agent cannot change MR metadata from the worktree")).toBeInTheDocument();
  expect(hold.getByRole("button", { name: "Done" })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "waiting for you" })).not.toHaveTextContent("mypy fails");
  expect(screen.getByTestId("ticket-health")).not.toHaveTextContent("What should Limo do"); // said once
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
  expect(panel.queryByLabelText("Tell Build what to fix on this MR")).toBeNull(); // one box, on demand
  await pickAction(panel, /^Fix on MR/);
  fireEvent.change(panel.getByLabelText("Tell Build what to fix on this MR"), {
    target: { value: "Use Decimal for money" },
  });
  fireEvent.click(panel.getByRole("button", { name: "Send to Build" }));
  expect(await panel.findByText("Sent: Build fixes it on this MR.")).toBeInTheDocument();
  const post = calls.find((c) => c.method === "POST" && c.path === "/api/projects/shop/tickets/TKT-1/review");
  expect(post?.body).toEqual({ text: "Use Decimal for money" });
});

test("Feedback sent while the ticket's run is under way is queued and listed until that run ends", async () => {
  await openBoard({
    "POST /api/projects/shop/tickets/TKT-1/review": { status: 200, body: { run: null, reason: "queued" } },
    "/api/projects/shop/tickets/TKT-1/review": ["Raise coverage to 80%"],
  });
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  await pickAction(panel, /^Fix on MR/);
  fireEvent.change(panel.getByLabelText("Tell Build what to fix on this MR"), {
    target: { value: "Raise coverage to 80%" },
  });
  fireEvent.click(panel.getByRole("button", { name: "Send to Build" }));
  expect(
    await panel.findByText("Queued: Build gets it once the run under way finishes."),
  ).toBeInTheDocument();
  expect(
    await panel.findByText("Queued for Build, sent once the run under way finishes"),
  ).toBeInTheDocument();
  expect(panel.getByText("Raise coverage to 80%")).toBeInTheDocument();
});

test("an approved MR turns its card green and says approved", async () => {
  await openBoard({}, { approved: true, auto_merge: "on" });
  const card = await screen.findByTestId("ticket-TKT-1");
  expect(card).toHaveAttribute("data-tone", "success");
  expect(within(card).getByRole("link", { name: "PR #51 approved" })).toBeInTheDocument();
  expect(within(card).getByText("auto-merge")).toBeInTheDocument();
});

test("a not yet approved MR keeps the ticket's own tone", async () => {
  await openBoard();
  const card = await screen.findByTestId("ticket-TKT-1");
  expect(card).not.toHaveAttribute("data-tone", "success");
  expect(within(card).queryByText(/approved/)).toBeNull();
});

test("a refused auto-merge shows on the card and its reason in the details", async () => {
  await openBoard(
    {},
    { auto_merge: "refused", auto_merge_error: "gitlab PUT …/merge failed: 405: Method Not Allowed" },
  );
  const card = await screen.findByTestId("ticket-TKT-1");
  expect(within(card).getByText("auto-merge refused")).toBeInTheDocument();
  fireEvent.click(card);
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  expect((await panel.findAllByText(/405: Method Not Allowed/)).length).toBeGreaterThan(0);
});

test("the details say when auto-merge is off for the repo", async () => {
  await openBoard();
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  expect(await panel.findByText(/Settings › repo › Auto-merge/)).toBeInTheDocument();
});
