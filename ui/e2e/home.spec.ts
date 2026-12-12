import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("home dashboard renders every section in light and dark with AA contrast", async ({ page }) => {
  for (const mode of ["light", "dark"]) {
    await page.goto("/");
    await page.evaluate((m) => localStorage.setItem("limo-theme", m), mode);
    await page.reload();
    await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Home" }).click();
    await expect(page.getByTestId("home-project")).toBeVisible();
    for (const name of ["Tickets", "Needs you", "Requirements", "Agent activity", "Cost by agent"])
      await expect(page.getByRole("region", { name, exact: true })).toBeVisible();
    await expect(page.getByTestId("stage-todo")).toBeVisible();
    await expect(page.getByTestId("activity-build")).toBeVisible();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
  }
});
