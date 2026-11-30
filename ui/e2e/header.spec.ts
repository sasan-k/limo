import { expect, test } from "@playwright/test";

const PAGES = ["Agents", "Board", "Inbox", "Prompts", "Cost"];

test("FT-208.4 the Project switcher sits in the top right corner directly beside the Runner switch on every page", async ({
  page,
}) => {
  await page.goto("/");
  const header = page.getByRole("banner");
  for (const name of PAGES) {
    await header.getByRole("button", { name, exact: true }).click();
    const switcher = header.locator("label", { hasText: "Project" });
    await expect(switcher.getByRole("combobox")).toHaveValue("shop");
    const box = await switcher.boundingBox();
    const runner = await header.getByRole("button", { name: "Runner off" }).boundingBox();
    const bar = await header.boundingBox();
    const width = page.viewportSize()?.width ?? 0;
    if (!box || !runner || !bar) throw new Error("header element not laid out");
    expect(width - (box.x + box.width)).toBeLessThanOrEqual(32);
    expect(box.y).toBeGreaterThanOrEqual(bar.y);
    expect(box.y + box.height).toBeLessThanOrEqual(bar.y + bar.height);
    const gap = box.x - (runner.x + runner.width);
    expect(gap).toBeGreaterThanOrEqual(0);
    expect(gap).toBeLessThanOrEqual(16);
    expect(Math.abs(box.y + box.height / 2 - (runner.y + runner.height / 2))).toBeLessThanOrEqual(8);
  }
});
