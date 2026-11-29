import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("Architecture page shows context documents, ADR status and history, in light and dark with AA contrast", async ({
  page,
}) => {
  for (const mode of ["light", "dark"]) {
    await page.goto("/");
    await page.evaluate((m) => localStorage.setItem("limo-theme", m), mode);
    await page.reload();
    await page
      .getByRole("navigation", { name: "pages" })
      .getByRole("button", { name: "Architecture" })
      .click();
    for (const name of ["Init existing", "Init new", "Refresh"])
      await expect(page.getByRole("button", { name })).toBeEnabled();
    const files = page.getByRole("navigation", { name: "context files" });
    await expect(files.getByRole("region", { name: "Snapshot" }).getByText("INDEX.md")).toBeVisible();
    await expect(files.getByRole("region", { name: "Questions" }).getByText("questions.md")).toBeVisible();
    await files.getByRole("button", { name: /ADR-1\.md/ }).click();
    const doc = page.getByRole("article", { name: "context/adr/ADR-1.md" });
    await expect(doc.getByText("# ADR-1: FastAPI engine")).toBeVisible();
    await expect(files.getByText("accepted")).toBeVisible();
    await doc.getByRole("button", { name: "History" }).click();
    await doc.getByRole("button", { name: /init/ }).click();
    await expect(doc.getByText("+# ADR-1: FastAPI engine")).toBeVisible();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
  }
});
