import { fireEvent, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";

import { board, detail } from "./boardFixtures";
import { PlainText, menuItem, renderApp, serveApi } from "./harness";

const REPORT = "# Troubleshooting TKT-1: Cart shows a total\n\n## Limo's MR records\n- ask_pending: 'new'\n";

test("the ⋯ menu opens the ticket's troubleshooting report, to copy as one page", async () => {
  window.matchMedia = vi.fn().mockReturnValue({ matches: false });
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.assign(navigator, { clipboard: { writeText } });
  const calls = serveApi({
    current: {
      "/api/projects": [{ name: "shop" }],
      "/api/projects/shop/board": board("planned"),
      "/api/projects/shop/board/TKT-1": detail(),
      "/api/projects/shop/board/TKT-1/troubleshoot": new PlainText(REPORT),
    },
  });
  renderApp();
  fireEvent.click(screen.getByRole("button", { name: "Board" }));
  fireEvent.click(await screen.findByTestId("ticket-TKT-1"));
  const panel = within(await screen.findByRole("dialog", { name: "ticket TKT-1" }));
  expect(calls.some((c) => c.path.endsWith("/troubleshoot"))).toBe(false); // only when asked
  fireEvent.click(await menuItem(panel, /^Troubleshooting report/));
  const box = within(panel.getByRole("region", { name: "troubleshooting report" }));
  expect(await box.findByText(/ask_pending: 'new'/)).toBeInTheDocument();
  fireEvent.click(box.getByRole("button", { name: /Copy/ }));
  expect(writeText).toHaveBeenCalledWith(REPORT);
  expect(await box.findByRole("button", { name: /Copied/ })).toBeInTheDocument();
});
