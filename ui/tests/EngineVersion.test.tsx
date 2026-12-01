import { screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import type { EngineVersion } from "@/api/types";

import { card, renderApp, serveApi } from "./harness";

beforeEach(() => {
  vi.unstubAllGlobals();
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
});

const RUNNING: EngineVersion = {
  commit: "69eaf73c0ffee00000000000000000000000000a",
  started_at: "2026-12-01T09:00:00+00:00",
  checkout: "69eaf73c0ffee00000000000000000000000000a",
  stale: false,
};

test("FT-32.3 the sidebar shows the commit the engine runs", async () => {
  serveApi({ current: { "/api/agent-cards": [card()], "/api/version": RUNNING } });
  renderApp("Agents");
  expect(await screen.findByText("69eaf73")).toBeInTheDocument();
  expect(screen.queryByText(/Restart engine/)).toBeNull();
});

test("FT-32.4 after a pull without a restart the sidebar asks for a restart", async () => {
  const stale = { ...RUNNING, checkout: "b1d2e3f400000000000000000000000000000000", stale: true };
  serveApi({ current: { "/api/agent-cards": [card()], "/api/version": stale } });
  renderApp("Agents");
  const warning = await screen.findByText("Restart engine · runs 69eaf73");
  expect(warning.parentElement).toHaveAttribute("title", expect.stringContaining("checkout is at b1d2e3f"));
});
