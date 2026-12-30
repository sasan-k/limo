import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("the Inbox shows the QA proof (video, screenshot, real response) and the docs summary, in light and dark", async ({
  page,
}) => {
  for (const mode of ["light", "dark"]) {
    await page.goto("/");
    await page.evaluate((m) => localStorage.setItem("limo-theme", m), mode);
    await page.reload();
    await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Inbox" }).click();
    const item = page.getByTestId("inbox-TKT-1");
    await expect(item.getByText("It works")).toBeVisible();
    const video = item.getByLabel("Video: Adding two apples shows $6.00");
    await expect
      .poll(() => video.evaluate((v: HTMLVideoElement) => v.videoWidth), { message: "the video loads" })
      .toBe(1280);
    const image = item.getByRole("img", { name: /Screenshot/ });
    await image.scrollIntoViewIfNeeded();
    await expect.poll(() => image.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBe(1280);
    await expect(item.getByText(/^\$ curl http/)).toBeVisible();
    await expect(item.getByText(/^HTTP 200/)).toBeVisible();
    await expect(item.getByText("User guide updated")).toBeVisible();
    await expect(item.getByText("README.md", { exact: true })).toBeVisible();
    await expect(item.getByRole("button", { name: "Approve, open the MR" })).toBeEnabled();
    await expect(item.getByRole("button", { name: "Send back to Build" })).toBeDisabled();
    await expect(item.getByRole("button", { name: "Run QA again" })).toBeEnabled();
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
    if (process.env.PROOF_SHOT)
      await page.screenshot({ path: `${process.env.PROOF_SHOT}-${mode}.png`, fullPage: true });
  }
});
