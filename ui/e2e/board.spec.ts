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
    await panel.getByRole("button", { name: /^Ticketed/ }).click();
    await panel.getByRole("heading", { name: "Scenarios" }).click();
    await expect(panel.getByText(/Scenario: Cart total includes tax/)).toBeVisible();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
    await panel.getByRole("button", { name: "Close" }).click();
    await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Inbox" }).click();
    await expect(page.getByText("Nothing waiting for you.")).toBeVisible();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
  }
});

test("FT-13.17 todo tickets dragged onto planning stay there as queued; dragging back dequeues", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  const todo = page.getByRole("region", { name: "todo" });
  const planned = page.getByRole("region", { name: "planning" });
  for (const id of ["TKT-1", "TKT-2"]) {
    await todo.getByTestId(`ticket-${id}`).dragTo(planned);
    const card = planned.getByTestId(`ticket-${id}`);
    await expect(card).toHaveAttribute("data-queued", "true");
    await expect(card.getByText("queued to plan")).toBeVisible();
    await expect(todo.getByTestId(`ticket-${id}`)).toHaveCount(0);
  }
  expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
  for (const id of ["TKT-1", "TKT-2"]) {
    await planned.getByTestId(`ticket-${id}`).dragTo(todo);
    await expect(todo.getByTestId(`ticket-${id}`)).toBeVisible();
    await expect(todo.getByTestId(`ticket-${id}`)).not.toHaveAttribute("data-queued", "true");
  }
  await expect(planned.getByText("queued to plan")).toHaveCount(0);
});

test("FT-13.18 Queue to plan in ticket details queues the ticket; Back to todo dequeues it", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  const planned = page.getByRole("region", { name: "planning" });
  await page.getByTestId("ticket-TKT-3").click();
  const panel = page.getByRole("dialog", { name: "ticket TKT-3" });
  await panel.getByRole("button", { name: "Ticket actions" }).click();
  await panel.getByRole("menuitem", { name: "Queue to plan" }).click();
  await expect(planned.getByTestId("ticket-TKT-3")).toHaveAttribute("data-queued", "true");
  await panel.getByRole("button", { name: "Ticket actions" }).click();
  await panel.getByRole("menuitem", { name: "Back to todo" }).click();
  await expect(page.getByRole("region", { name: "todo" }).getByTestId("ticket-TKT-3")).toBeVisible();
});

test("FT-207.7 board filter is remembered across reload and cleared by Clear", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  await page.getByLabel("Requirement").selectOption("RQ-1");
  await page.getByLabel("Search").fill("tax");
  await page.reload();
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  await expect(page.getByLabel("Requirement")).toHaveValue("RQ-1");
  await expect(page.getByLabel("Search")).toHaveValue("tax");
  await expect(page.getByTestId("ticket-TKT-2")).toBeVisible();
  await expect(page.getByTestId("ticket-TKT-1")).toHaveCount(0);
  await expect(page.getByTestId("ticket-TKT-3")).toHaveCount(0);
  await page.getByRole("button", { name: "Clear" }).click();
  await page.reload();
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  await expect(page.getByLabel("Requirement")).toHaveValue("All");
  await expect(page.getByLabel("Search")).toHaveValue("");
  await expect(page.getByTestId("ticket-TKT-1")).toBeVisible();
});

test("ticket details close on a press outside the panel", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  await page.getByTestId("ticket-TKT-2").click();
  const panel = page.getByRole("dialog", { name: "ticket TKT-2" });
  await expect(panel).toBeVisible();
  await panel.click({ position: { x: 20, y: 200 } });
  await expect(panel).toBeVisible();
  await page.getByRole("region", { name: "todo" }).click({ position: { x: 5, y: 5 } });
  await expect(panel).toBeHidden();
});
