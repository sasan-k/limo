import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import { splitAudit } from "@/components/AuditReport";

import { board, detail } from "./boardFixtures";
import { renderApp, serveApi } from "./harness";

const BASE = "/api/projects/shop/board/TKT-1/troubleshoot";
const RUN = {
  ...detail().runs[0]!,
  id: "a1",
  agent: "troubleshooter",
  ticket: null,
  status: "succeeded",
  args: "troubleshoot=tkt-1",
};
const REPORT = [
  "# Audit of TKT-1",
  "",
  "## For you",
  "**Why:** the plan never said which test command CI runs.",
  "",
  "## For an agent",
  "### Cause",
  "The plan's Verify step names `npm test`; CI runs `npm run test:ci`.",
].join("\n");

function open(diagnosis: unknown) {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-1": detail(),
      [`${BASE}/diagnosis`]: diagnosis,
      [`POST ${BASE}/diagnose`]: { status: 201, body: { ...RUN, status: "queued" } },
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  return calls;
}

async function steps() {
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  return within(await panel.findByRole("region", { name: "turns" }));
}

test("no Audit step while the ticket is within its round trips and budget", async () => {
  open({ run: null, text: null, due: [] });
  const flow = await steps();
  await flow.findAllByTestId("turn-badge");
  expect(flow.queryByTestId("audit-badge")).toBeNull();
});

test("Audit shows once due; it says why and Run audit starts the agent", async () => {
  const calls = open({ run: null, text: null, due: ["3 builds", "budget spent: $5.90 of $5.00"] });
  const flow = await steps();
  fireEvent.click(await flow.findByRole("button", { name: "Audit" }));
  const box = within(flow.getByTestId("audit-panel"));
  expect(box.getByText("Due: 3 builds · budget spent: $5.90 of $5.00")).toBeInTheDocument();
  fireEvent.click(box.getByRole("button", { name: /^Run audit$/ }));
  await waitFor(() =>
    expect(calls.some((c) => c.method === "POST" && c.path === `${BASE}/diagnose`)).toBe(true),
  );
});

test("an audit reads plainly for a person; the agent's part folds below and copies with its title", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.assign(navigator, { clipboard: { writeText } });
  open({ run: RUN, text: REPORT, due: ["3 builds"] });
  const flow = await steps();
  fireEvent.click(await flow.findByRole("button", { name: "Audit" }));
  const box = within(flow.getByTestId("audit-panel"));
  expect(box.getByText(/never said which test command/)).toBeVisible();
  expect(box.getByRole("button", { name: /Audit again/ })).toBeEnabled();
  fireEvent.click(box.getByText("For an agent"));
  fireEvent.click(box.getByRole("button", { name: /Copy for an agent/ }));
  expect(writeText).toHaveBeenCalledWith(
    "# Audit of TKT-1\n\n### Cause\nThe plan's Verify step names `npm test`; CI runs `npm run test:ci`.",
  );
});

test("a report written before the split is all for the person", () => {
  expect(splitAudit("# Diagnosis\n\n**Cause:** x")).toEqual({
    you: "# Diagnosis\n\n**Cause:** x",
    agent: null,
  });
});
