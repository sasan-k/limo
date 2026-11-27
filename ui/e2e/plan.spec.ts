import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("Plan page lists requirement documents and opens one, in light and dark with AA contrast", async ({
  page,
}) => {
  for (const mode of ["light", "dark"]) {
    await page.goto("/");
    await page.evaluate((m) => localStorage.setItem("limo-theme", m), mode);
    await page.reload();
    await page.getByRole("button", { name: "Plan" }).click();
    await page.getByRole("list", { name: "requirements" }).getByText("Bulk import").click();
    const view = page.getByRole("article", { name: "requirement RQ-2" });
    await expect(view.getByText("Import carts from CSV.")).toBeVisible();
    await expect(view.getByRole("button", { name: "Create tickets" })).toBeVisible();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
    await page.getByRole("button", { name: "Architecture" }).click();
    await expect(page.getByRole("region", { name: "architecture" })).toBeVisible();
  }
});
