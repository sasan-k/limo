import { fireEvent, screen, within } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { InboxItem, ResolverAudit } from "@/api/types";

import { renderApp, serveApi } from "./harness";

const ITEM: InboxItem = {
  id: "inc-4",
  project: "shop",
  ticket: "TKT-2",
  kind: "escalation",
  reason: "TKT-2's last run ended without moving it on.",
  detail: "Latest report: result: stopped …",
  created_at: "2026-12-07T09:00:00+00:00",
  choices: ["build"],
  stage: "build",
  run_id: "b9",
};

const ATTEMPT: ResolverAudit = {
  id: "i3",
  ticket: "TKT-2",
  k: 3,
  opened_at: "2026-12-07T08:00:00+00:00",
  trigger: "no-transition",
  why: "The build run finished but did not move the ticket on",
  sent_by: "runner",
  sent_by_text: "Limo's runner",
  ticket_status: "planned",
  resolver_run: { id: "r3", agent: "resolver", status: "succeeded", model: "m", cost: "0.30" },
  diagnosis: "build-env",
  confidence: "high",
  reasoning: "Local zed is older than CI's.",
  action: '{"type": "retry", "stage": "build", "note": "bump zed in mise.toml"}',
  outcome: "applied",
  outcome_text: "Retried build with a note",
  moves: [],
};

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

test("an escalation shows the run's full stop report, its failed commands and what the resolver tried", async () => {
  serveApi({
    current: {
      "/api/inbox": [ITEM],
      "/api/runs/b9/report": "## Stop reason\n- problem: zed still v0.22.0 after the pin",
      "/api/runs/b9/tool-calls": [
        { seq: 1, name: "read_file", target: "mise.toml", status: "ok", summary: "[tools]" },
        { seq: 2, name: "run_command", target: "zed version", status: "error", summary: "zed v0.22.0" },
      ],
      "/api/projects/shop/resolver-audit?ticket=TKT-2": [ATTEMPT],
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Inbox" }));
  const entry = within(await screen.findByTestId("inbox-TKT-2"));
  expect(await entry.findByText(/zed still v0.22.0 after the pin/)).toBeInTheDocument();
  expect(entry.getAllByRole("link", { name: "Run log" })[0]).toHaveAttribute(
    "href",
    "/api/runs/b9/tool-calls",
  );
  expect(await entry.findByText("run_command: zed version")).toBeInTheDocument();
  expect(entry.queryByText("read_file: mise.toml")).toBeNull();
  expect(await entry.findByText(/Local zed is older than CI's/)).toBeInTheDocument();
});
