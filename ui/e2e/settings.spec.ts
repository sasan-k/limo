import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("FT-1.28 settings page checks the seeded repo in light and dark with AA contrast", async ({ page }) => {
  for (const mode of ["light", "dark"]) {
    await page.goto("/");
    await page.evaluate((m) => localStorage.setItem("limo-theme", m), mode);
    await page.reload();
    await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Settings" }).click();
    const repo = page.getByRole("region", { name: "Repository · shop" });
    await repo.getByRole("button", { name: "Test connection" }).click();
    const checks = repo.getByRole("list", { name: "connection checks" });
    await expect(checks.getByRole("listitem")).toHaveCount(3);
    await expect(checks).toContainText("origin answers");
    await expect(page.getByRole("region", { name: "Engine" })).toContainText("ANTHROPIC_API_KEY");
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
  }
});
