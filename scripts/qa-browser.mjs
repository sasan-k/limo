// Runs one browser script with Limo's own Playwright and keeps what it shows: a video of the whole script and
// the screenshots it takes. Called by `qa browser` (qa.py).
//
// The script: export default async ({ page, step, shot, base }) => { … }
//   step("Adds two apples")   a caption at the bottom of the video, and a line in the output
//   await shot("total")       a screenshot, kept as <name>-total.png
import { existsSync, renameSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const [dir, name, script, base] = process.argv.slice(2);
const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const { chromium } = createRequire(join(root, "ui", "package.json"))("playwright");
const video = join(dir, `${name}.webm`);
if (existsSync(video)) {
  console.error(`qa: ${name}.webm exists: use another name`);
  process.exit(1);
}

const SIZE = { width: 1280, height: 720 };
const CAPTION = "limo-qa-caption";
const raw = join(dir, `.video-${name}`);
const kept = [];
const browser = await chromium.launch({ slowMo: 150 }).catch((e) => {
  console.error(e.message);
  console.error("qa: Chromium cannot start on this machine. Not fixable from here: a person runs `mise run setup`");
  console.error("qa: in Limo's folder, then presses Run QA again. Put that in the summary.");
  process.exit(1);
}); // slowMo: slow enough for a person to follow the video
const context = await browser.newContext({
  baseURL: base || undefined,
  viewport: SIZE,
  recordVideo: { dir: raw, size: SIZE },
});
const page = await context.newPage();
page.setDefaultTimeout(15_000);
page.on("pageerror", (e) => console.log(`page error: ${e.message}`));
page.on("console", (m) => m.type() === "error" && console.log(`console error: ${m.text()}`));

async function caption(text) {
  await page
    .evaluate(
      ([id, words]) => {
        document.getElementById(id)?.remove();
        if (!words) return;
        const el = document.createElement("div");
        el.id = id;
        el.setAttribute("aria-hidden", "true");
        el.textContent = words;
        el.style.cssText =
          "position:fixed;left:50%;bottom:16px;transform:translateX(-50%);z-index:2147483647;padding:8px 16px;" +
          "border-radius:999px;background:#111d;color:#fff;font:500 16px system-ui;pointer-events:none";
        document.body.append(el);
      },
      [CAPTION, text],
    )
    .catch(() => {}); // no page yet, or it is navigating: the line in the output still says it
}

const step = async (text) => {
  console.log(`step: ${text}`);
  await caption(text);
  await page.waitForTimeout(600);
};
const shot = async (label) => {
  const file = `${name}-${String(label).toLowerCase().replace(/[^a-z0-9]+/g, "-")}.png`;
  await caption("");
  await page.screenshot({ path: join(dir, file) });
  kept.push(file);
};

let failed = null;
try {
  const run = (await import(pathToFileURL(script).href)).default;
  if (typeof run !== "function") throw new Error("the script has no default export function");
  await run({ page, context, step, shot, base });
  await page.waitForTimeout(800);
} catch (e) {
  failed = e;
  await shot("failed").catch(() => {});
}
const recorded = page.video();
await context.close(); // finishes the video file
const file = await recorded?.path();
if (file && existsSync(file)) {
  renameSync(file, video);
  kept.unshift(`${name}.webm`);
}
await browser.close();
rmSync(raw, { recursive: true, force: true });
for (const f of kept) console.log(`evidence: ${f}`);
if (failed) {
  console.error(`the script failed: ${failed.message}`);
  process.exit(1);
}
