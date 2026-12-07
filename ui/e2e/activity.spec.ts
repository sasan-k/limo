import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const NOW = "2026-12-06T15:30:00+00:00";
const RUN = {
  id: "run-live",
  project: "shop",
  agent: "build",
  requirement: "RQ-1",
  ticket: "TKT-2",
  status: "running",
  model: "claude-sonnet-5-5",
  output: null,
  error: null,
  created_at: "2026-12-06T15:00:00+00:00",
  finished_at: null,
};
const ACTIVITY = {
  run_id: RUN.id,
  status: "running",
  created_at: RUN.created_at,
  now: NOW,
  session_started_at: "2026-12-06T15:01:00+00:00",
  last_event_at: "2026-12-06T15:20:00+00:00",
  events: [{ at: "2026-12-06T15:20:00+00:00", kind: "calls", text: "run_command npm test" }],
  in_flight: [{ name: "run_command", target: "npm test", started_at: "2026-12-06T15:20:00+00:00" }],
  processes: [{ pid: 4242, elapsed_s: 600, command: "mise exec -- npm test" }],
  last_calls: [
    {
      seq: 7,
      name: "write_file",
      target: "src/cart.py",
      status: "ok",
      summary: "",
      at: "2026-12-06T15:19:00+00:00",
    },
  ],
  command_timeout_s: 600,
  run_timeout_s: 1800,
};

test("What is it doing? shows a running run's live activity in ticket details", async ({ page }) => {
  await page.route("**/api/projects/shop/board/TKT-2", async (route) => {
    const detail = await (await route.fetch()).json();
    await route.fulfill({ json: { ...detail, runs: [RUN, ...detail.runs] } });
  });
  await page.route("**/api/runs/run-live/activity", (route) => route.fulfill({ json: ACTIVITY }));
  await page.goto("/");
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  await page.getByTestId("ticket-TKT-2").click();
  const panel = page.getByRole("dialog", { name: "ticket TKT-2" });
  await panel.getByRole("button", { name: "What is it doing?" }).click();
  const activity = panel.getByRole("region", { name: "activity of the build run" });
  await expect(activity.getByText("last agent event 10m 00s ago")).toBeVisible();
  await expect(
    activity.getByRole("region", { name: "in flight" }).getByText("run_command npm test"),
  ).toBeVisible();
  await expect(
    activity.getByRole("table", { name: "processes" }).getByText("mise exec -- npm test"),
  ).toBeVisible();
  await expect(
    activity.getByRole("table", { name: "last tool calls" }).getByText("src/cart.py"),
  ).toBeVisible();
  expect((await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze()).violations).toEqual([]);
  await panel.getByRole("button", { name: "What is it doing?" }).click();
  await expect(activity).toBeHidden();
});

test("a ticket with no run under way has no What is it doing? button", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("navigation", { name: "pages" }).getByRole("button", { name: "Board" }).click();
  await page.getByTestId("ticket-TKT-2").click();
  const panel = page.getByRole("dialog", { name: "ticket TKT-2" });
  await expect(panel.getByRole("heading", { name: /./ }).first()).toBeVisible();
  await expect(panel.getByRole("button", { name: "What is it doing?" })).toHaveCount(0);
});
