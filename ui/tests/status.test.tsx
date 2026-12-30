import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";

import { StatusBadge } from "@/components/StatusBadge";
import { agentHue, requirementHue } from "@/lib/hues";
import { STATUS, statusLook } from "@/lib/status";

const TICKET_STATUSES = ["todo", "planned", "built", "verified", "review", "done", "blocked", "abandoned"];

test("every ticket status has its own tone and icon", () => {
  for (const status of TICKET_STATUSES) expect(Object.keys(STATUS.ticket)).toContain(status);
});

test("an unknown status falls back to a neutral badge", () => {
  expect(statusLook("ticket", "nope").tone).toBe("neutral");
});

test("a badge shows its label with spaces and its tone", () => {
  render(<StatusBadge kind="incident" status="needs_human" />);
  const badge = screen.getByText("needs human");
  expect(badge).toHaveAttribute("data-tone", "danger");
  expect(badge.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
});

test("every ADR status has a tone", () => {
  expect(statusLook("adr", "proposed").tone).toBe("info");
  expect(statusLook("adr", "accepted").tone).toBe("success");
  expect(statusLook("adr", "rejected").tone).toBe("danger");
  expect(statusLook("adr", "superseded").tone).toBe("neutral");
});

test("each agent has its own hue and requirements cycle through all eight", () => {
  const agents = ["architecture", "spec", "plan", "build", "verify", "close", "resolver"];
  expect(new Set(agents.map(agentHue)).size).toBe(agents.length);
  expect(agentHue("nope")).toBe(7);
  // the agents side by side on most tickets (Verify is off by default, Close seldom runs); pink (7) is too
  // near the resolver's plum
  const onTicket = ["plan", "build", "qa", "docs", "resolver"];
  expect(onTicket.map(agentHue)).not.toContain(7);
  expect(new Set(onTicket.map(agentHue)).size).toBe(onTicket.length);
  expect([1, 2, 8, 9].map((n) => requirementHue(`RQ-${n}`))).toEqual([1, 2, 8, 1]);
});
