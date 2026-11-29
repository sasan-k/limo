import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("FT-204.17 the Approval mode switch sets Manual and survives reload, in light and dark with AA contrast", async ({
  page,
}) => {
  for (const mode of ["light", "dark"]) {
    await page.goto("/");
    await page.evaluate((m) => localStorage.setItem("limo-theme", m), mode);
    await page.reload();
    const controls = page.getByRole("group", { name: "Runner controls" });
    await expect(controls.getByRole("button", { name: "Runner off" })).toBeVisible();
    const auto = controls.getByRole("button", { name: "Approval: Auto" });
    await expect(auto).toBeEnabled();
    await auto.click();
    await expect(controls.getByRole("button", { name: "Approval: Manual" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await page.reload();
    await expect(controls.getByRole("button", { name: "Approval: Manual" })).toBeEnabled();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
    await controls.getByRole("button", { name: "Approval: Manual" }).click();
    await expect(controls.getByRole("button", { name: "Approval: Auto" })).toBeVisible();
  }
});
