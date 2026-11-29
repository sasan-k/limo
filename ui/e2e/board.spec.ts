import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("FT-13.11 board, ticket details and inbox render in light and dark with AA contrast", async ({
  page,
}) => {
  for (const mode of ["light", "dark"]) {
    await page.goto("/");
    await page.evaluate((m) => localStorage.setItem("limo-theme", m), mode);
    await page.reload();
    await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
    await expect(page.getByRole("region", { name: "todo" }).getByText("TKT-2")).toBeVisible();
    await expect(page.getByTestId("ticket-TKT-2").getByText("depends on TKT-1")).toBeVisible();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
    await page.getByTestId("ticket-TKT-2").click();
    const panel = page.getByRole("dialog", { name: "ticket TKT-2" });
    await expect(panel.getByText(/Scenario: Cart total includes tax/)).toBeVisible();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
    await panel.getByRole("button", { name: "Close" }).click();
    await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Inbox" }).click();
    await expect(page.getByText("Nothing waiting for you.")).toBeVisible();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
  }
});

test("FT-13.17 a todo ticket dragged onto planned stays there as next; dragging back clears it", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  const todo = page.getByRole("region", { name: "todo" });
  const planned = page.getByRole("region", { name: "planned" });
  await page.getByTestId("ticket-TKT-2").dragTo(planned);
  await expect(page.getByRole("note").getByText("TKT-2 waits on TKT-1")).toBeVisible();
  await expect(todo.getByTestId("ticket-TKT-2")).toBeVisible();
  await page.getByTestId("ticket-TKT-1").dragTo(planned);
  const card = planned.getByTestId("ticket-TKT-1");
  await expect(card).toHaveAttribute("data-next", "true");
  await expect(card.getByText("next to plan")).toBeVisible();
  await expect(todo.getByTestId("ticket-TKT-1")).toHaveCount(0);
  expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
  await card.dragTo(todo);
  await expect(todo.getByTestId("ticket-TKT-1")).not.toHaveAttribute("data-next", "true");
});

test("FT-13.18 Plan next in ticket details picks the ticket; Back to todo clears it", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  const planned = page.getByRole("region", { name: "planned" });
  await page.getByTestId("ticket-TKT-3").click();
  const panel = page.getByRole("dialog", { name: "ticket TKT-3" });
  await panel.getByRole("button", { name: "Plan next" }).click();
  await expect(planned.getByTestId("ticket-TKT-3")).toHaveAttribute("data-next", "true");
  await panel.getByRole("button", { name: "Back to todo" }).click();
  await expect(page.getByRole("region", { name: "todo" }).getByTestId("ticket-TKT-3")).toBeVisible();
  await page.getByTestId("ticket-TKT-2").click();
  const waiting = page.getByRole("dialog", { name: "ticket TKT-2" });
  await waiting.getByRole("button", { name: "Plan next" }).click();
  await expect(waiting.getByText("TKT-2 waits on TKT-1")).toBeVisible();
});
