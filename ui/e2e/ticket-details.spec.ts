import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const MR = {
  number: 245,
  url: "https://gitlab.example/acme/shop/-/merge_requests/245",
  state: "open",
  kind: "MR",
  approved: false,
  auto_merge: "off",
  auto_merge_error: "",
};

const run = (id: string, agent: string, at: string, extra: Record<string, unknown> = {}) => ({
  id,
  project: "shop",
  agent,
  requirement: null,
  ticket: "TKT-2",
  status: "succeeded",
  model: "claude-sonnet-5-5",
  output: "done",
  error: null,
  created_at: at,
  finished_at: at,
  cost: "0.800000",
  tokens: { input: 200000, output: 40000, cache_read: 900000, cache_write: 60000 },
  tool_calls: 40,
  attempt: 1,
  ...extra,
});

/** Run tokens adding up to `n` (all input). */
const few = (n: number) => ({ input: n, output: 0, cache_read: 0, cache_write: 0 });

const BACK = {
  at: "2026-12-11T19:32:00+00:00",
  from_status: "review",
  to_status: "built",
  by: "limo",
  run_id: null,
  reason: "New review comments on MR #245: use casefold, not lower",
};

const pushed = (at: string) => ({
  ...BACK,
  at,
  from_status: "verified",
  to_status: "review",
  reason: "Build finished; its MR opens for review",
});

/** Into review twice (two pushes to the MR), back to Build once in between; newest first. */
const MOVES = [pushed("2026-12-11T19:50:00+00:00"), BACK, pushed("2026-12-11T19:25:00+00:00")];

const BUILD_REPORT = [
  "# Build report TKT-2",
  "## Files changed",
  "- `src/cart.py` (edited)",
  "## Pre-review gate",
  "- scenarios tested: ✅",
  "- CI jobs:",
  "  - ✅ unit: pytest — passed",
  "  - ⚠️ acceptance: not run — needs the staging database",
].join("\n");

/** A ticket in review that went back once: overview, health, action bar and its turns. */
async function serveRich(page: import("@playwright/test").Page) {
  await page.route("**/api/runs/r4/report", (route) => route.fulfill({ body: BUILD_REPORT }));
  await page.route("**/api/projects/shop/board/TKT-2?docs=false", async (route) => {
    const d = await (await route.fetch()).json();
    await route.fulfill({
      json: {
        ...d,
        ticket: {
          ...d.ticket,
          status: "review",
          mr: MR,
          issue: { number: 372, url: "https://x/372" },
          build_tries: 2,
        },
        waiting_on: [],
        review_rounds: 1,
        review_round_limit: 5,
        runs: [
          run("r5", "verify", "2026-12-11T19:45:00+00:00", { tokens: few(60000) }),
          run("r4", "build", "2026-12-11T19:35:00+00:00", { attempt: 2, tokens: few(3200000) }),
          run("r3", "verify", "2026-12-11T19:20:00+00:00", { status: "failed", error: "pytest: 2 failed" }),
          run("r2", "build", "2026-12-11T19:05:00+00:00"),
          run("r1", "plan", "2026-12-11T18:50:00+00:00", { tokens: few(250000) }),
        ],
        moves: MOVES,
        merge_log: [
          {
            number: 245,
            at: "2026-12-11T19:29:00+00:00",
            last_at: "2026-12-11T19:53:00+00:00",
            tries: 7,
            text: "Auto-merge is off for this repo: a person merges it",
          },
        ],
      },
    });
  });
}

test("a ticket in review shows its overview, actions and turns with AA contrast", async ({ page }) => {
  await serveRich(page);
  for (const mode of ["light", "dark"]) {
    await page.goto("/");
    await page.evaluate((m) => localStorage.setItem("limo-theme", m), mode);
    await page.reload();
    await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
    await page.getByTestId("ticket-TKT-2").click();
    const panel = page.getByRole("dialog", { name: "ticket TKT-2" });
    await expect(panel.getByTestId("ticket-health")).toContainText("Waiting on reviewers");
    await panel.getByRole("button", { name: "Ticket actions" }).click();
    await expect(panel.getByRole("menuitem", { name: "Check MR" })).toBeVisible();
    await page.keyboard.press("Escape");
    const turns = panel.getByRole("region", { name: "turns" });
    await expect(turns.getByTestId("step-headline")).toContainText("Updated MR #245");
    await turns.getByRole("button", { name: /^Verify 1/ }).click();
    await expect(turns.getByTestId("step-headline")).toContainText("pytest: 2 failed");
    await expect(turns.getByTestId("turn-detail")).toContainText("Why");
    await turns.getByRole("button", { name: /^Plan 1/ }).click();
    await expect(turns.getByTestId("turn-detail")).toContainText("Done");
    await turns.getByRole("button", { name: /^Build 2/ }).click();
    await expect(turns.getByRole("region", { name: "quality gate" })).toContainText("acceptance: not run");
    await expect(turns.getByRole("region", { name: "what changed" })).toContainText("src/cart.py");
    if (process.env.SHOT_DIR)
      await turns
        .getByTestId("turn-detail")
        .screenshot({ path: `${process.env.SHOT_DIR}/build-${mode}.png` });
    await expect(panel.getByTestId("ticket-cost")).toBeVisible();
    if (process.env.SHOT_DIR) await panel.screenshot({ path: `${process.env.SHOT_DIR}/ticket-${mode}.png` });
    expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
  }
});
