import { fireEvent, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import type { InboxItem } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const BASE = "/api/projects/shop/tickets/TKT-1";

const HELD: InboxItem = {
  id: "run-q1",
  project: "shop",
  ticket: "TKT-1",
  kind: "approval",
  reason: "QA tried the change",
  created_at: "2026-12-29T14:05:00+00:00",
  choices: [],
  link: null,
  stage: "qa",
  run_id: "run-q1",
};

test("Run QA again needs no note", async () => {
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/runner": { enabled: false },
      "/api/inbox": [HELD],
      [`${BASE}/proof`]: { qa: null, docs: null },
      [`${BASE}/rerun-qa`]: { run: null, reason: "started" },
    },
  });
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Inbox" }));
  const item = within(await screen.findByTestId("inbox-TKT-1"));
  fireEvent.click(item.getByRole("button", { name: "Run QA again" }));
  await vi.waitFor(() =>
    expect(calls.filter((c) => c.method === "POST")).toMatchObject([{ path: `${BASE}/rerun-qa` }]),
  );
});
