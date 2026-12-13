import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { MrLogEntry } from "@/api/types";

import { board, detail } from "./boardFixtures";
import { openStep, renderApp, serveApi } from "./harness";

const REFUSED: MrLogEntry = {
  number: 7,
  at: "2026-12-08T10:00:00+00:00",
  last_at: "2026-12-08T11:00:00+00:00",
  tries: 12,
  text: "The host refused auto-merge; tried again on each check: 405 Method Not Allowed",
  kind: "event",
};

const CHECK: MrLogEntry = {
  number: 7,
  at: "2026-12-08T09:30:00+00:00",
  last_at: "2026-12-08T11:05:00+00:00",
  tries: 34,
  text: "Nothing to do: pipeline passed; waiting for approval",
  kind: "check",
};

const OFF: MrLogEntry = {
  number: 7,
  at: "2026-12-08T09:00:00+00:00",
  last_at: "2026-12-08T09:00:00+00:00",
  tries: 1,
  text: "Auto-merge is off for this repo (Settings › repo › Auto-merge): a person merges it",
  kind: "event",
};

const MR = {
  number: 7,
  url: "https://x/7",
  state: "open",
  kind: "MR",
  approved: false,
  auto_merge: "refused",
  auto_merge_error: "",
};

beforeEach(() => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

function open(log: MrLogEntry[]) {
  const b = board("review");
  serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": b,
      "/api/projects/shop/board/TKT-1": {
        ...detail(),
        ticket: { ...b.tickets[0]!, mr: log.length ? MR : null },
        merge_log: log,
      },
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
}

test("ticket details show what each MR check did about merging, a repeated line once with its count", async () => {
  open([REFUSED, OFF]);
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  await openStep(panel, /^MR opened Opened MR #7/);
  const log = within(await panel.findByRole("region", { name: "merge-log" }));
  const lines = log.getAllByRole("listitem");
  expect(lines[0]).toHaveTextContent(REFUSED.text);
  expect(lines[0]).toHaveTextContent("#7");
  expect(lines[0]).toHaveTextContent("12 checks");
  expect(lines[1]).toHaveTextContent(OFF.text);
  expect(lines[1]).not.toHaveTextContent("checks");
});

test("each check's decision shows on top, marked check, with how many checks said it", async () => {
  open([CHECK, REFUSED, OFF]);
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  await openStep(panel, /^MR opened Opened MR #7/);
  const lines = within(await panel.findByRole("region", { name: "merge-log" })).getAllByRole("listitem");
  expect(lines[0]).toHaveTextContent(CHECK.text);
  expect(lines[0]).toHaveTextContent("34 checks");
  expect(within(lines[0]!).getByText("check")).toBeInTheDocument();
  expect(within(lines[1]!).queryByText("check")).toBeNull();
});

test("no merge log before the ticket has an MR", async () => {
  open([]);
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  await panel.findByRole("list", { name: "steps in order" });
  expect(panel.queryByRole("button", { name: /^MR / })).toBeNull();
});
