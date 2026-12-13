import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import { board, detail } from "./boardFixtures";
import { PlainText, menuItem, renderApp, serveApi } from "./harness";

const REPORT = "# Troubleshooting TKT-1: Cart shows a total\n\n## Limo's MR records\n- ask_pending: 'new'\n";
const BASE = "/api/projects/shop/board/TKT-1/troubleshoot";
const RUN = {
  ...detail().runs[0]!,
  id: "d1",
  agent: "troubleshooter",
  ticket: null,
  status: "succeeded",
  args: "troubleshoot=tkt-1",
};
const DIAGNOSIS = "# Diagnosis of TKT-1\n\n**Cause:** the fix pass never pushes its commits.";

function open(routes: Record<string, unknown>) {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-1": detail(),
      [BASE]: new PlainText(REPORT),
      ...routes,
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  return calls;
}

async function troubleshoot() {
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  fireEvent.click(await menuItem(panel, /^Troubleshoot/));
  return within(panel.getByRole("region", { name: "troubleshoot" }));
}

test("Troubleshoot shows the latest diagnosis: the cause and how to fix it", async () => {
  open({ [`${BASE}/diagnosis`]: { run: RUN, text: DIAGNOSIS } });
  const box = await troubleshoot();
  expect(await box.findByText(/the fix pass never pushes its commits/)).toBeInTheDocument();
  expect(box.getByRole("button", { name: /Diagnose again/ })).toBeEnabled();
});

test("Diagnose starts the troubleshooter; the raw records fold below, fetched only when opened", async () => {
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.assign(navigator, { clipboard: { writeText } });
  const calls = open({
    [`${BASE}/diagnosis`]: { run: null, text: null },
    [`POST ${BASE}/diagnose`]: { status: 201, body: { ...RUN, status: "queued" } },
  });
  const box = await troubleshoot();
  expect(calls.some((c) => c.path === BASE)).toBe(false); // the records only when asked
  fireEvent.click(await box.findByRole("button", { name: /^Diagnose$/ }));
  await waitFor(() =>
    expect(calls.some((c) => c.method === "POST" && c.path === `${BASE}/diagnose`)).toBe(true),
  );
  fireEvent.click(box.getByText("Records"));
  expect(await box.findByText(/ask_pending: 'new'/)).toBeInTheDocument();
  fireEvent.click(box.getByRole("button", { name: /Copy/ }));
  expect(writeText).toHaveBeenCalledWith(REPORT);
});
