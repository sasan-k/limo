// Part of `mise run setup`: make sure the browser that QA and the e2e tests use really starts. Downloading it is
// not enough on a bare Linux (or WSL): it also needs system libraries, which only sudo can install.
import { spawnSync } from "node:child_process";
import { createRequire } from "node:module";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const ui = join(resolve(dirname(fileURLToPath(import.meta.url)), ".."), "ui");
const { chromium } = createRequire(join(ui, "package.json"))("playwright");

async function problem() {
  try {
    await (await chromium.launch()).close();
    return null;
  } catch (e) {
    return e.message;
  }
}

let wrong = await problem();
if (wrong && process.platform === "linux") {
  console.log("Chromium does not start yet: installing the system libraries it needs (sudo may ask for your password)");
  spawnSync("npx", ["playwright", "install-deps", "chromium"], { cwd: ui, stdio: "inherit" });
  wrong = await problem();
}
if (wrong) {
  console.error(`Chromium still does not start, so QA cannot try UI changes:\n${wrong}`);
  process.exit(1);
}
console.log("Chromium starts: QA can use it");
