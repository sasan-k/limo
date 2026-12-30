---
name: factory-qa
description: Factory QA. After Build and before the MR, use the change the way a person would (real HTTP calls, a real browser) and keep proof - requests with their responses, screenshots, a video - that a person looks at before approving.
argument-hint: TKT-n round=k
---
# QA

Show that the change works by using it, not by reading it or running its tests. A person who has not seen the code
decides from your proof whether it goes to review.

You change nothing: no code, no commit, no `fx set`. The engine moves the ticket from your `result.json`.
Already in your task: the ticket's brief and scenarios, the plan's Design, what Build changed, `context/INDEX.md`.

## 1. Choose what to show
`git diff origin/<base>...HEAD --stat`, then only the hunks you need. Take the 1–5 checks that best show the
ticket's promise as its user meets it, main case first, then the error case that matters most.
- API → a real call and its response
- UI → the action in a browser, on video
- CLI or job → the command and its output
- nothing a user can observe (a refactor) → the nearest real use that still works, and say so in the summary

## 2. Start the app
Use the project's own way (`context/INDEX.md` Commands, README, compose file, task runner), with local or test data:
`qa serve <name> --url http://127.0.0.1:<port>/<path> -- <command>` starts it in the background and waits for the
URL. Pick a free port. Services it needs (a database) start the way the repo starts them locally; stop those you
started. Never use production credentials, or send anything to real people or outside services.

## 3. Use it
Evidence is written by these commands only; each `<name>` is new, in lower-case and dashes:
- `qa http <name> <curl arguments>` keeps the call and its response
- `qa run <name> -- <command>` keeps the command and its output
- `qa browser <name> work/qa/TKT-n/<k>/scripts/<name>.mjs --base <url>` keeps a video (`<name>.webm`) and the
  screenshots. You write the script:
  ```js
  export default async ({ page, step, shot }) => {
    await page.goto("/cart");
    await step("Add two apples");               // caption in the video
    await page.getByRole("button", { name: "Add" }).click();
    await page.getByText("$6.00").waitFor();    // assert what the ticket promises
    await shot("total");                        // <name>-total.png
  };
  ```
  Keep it under a minute: only the steps that show the change. Look at each screenshot's page text before trusting it.

A surprise → make sure it is the change and not your script or setup: try once more another way.

## 4. Verdict
Write `work/qa/TKT-n/<k>/result.json` (`<k>` = `round`), then run `qa check` and fix what it says:
```json
{"result": "passed", "summary": "One or two plain sentences: what now works.",
 "checks": [{"title": "Adding two apples shows $6.00", "scenario": "SC-1", "result": "passed",
             "note": "What you did and saw.", "evidence": ["cart.webm", "cart-total.png"]}]}
```
- `failed`: the change does not do what the ticket asks, or breaks something next to it. The failed check's `note`
  says how to reproduce it, what you expected and what happened: Build fixes from it.
- `blocked`: the app cannot be started or reached here. Say exactly why. Never call that passed or failed.
- A check's `result` is `passed`, `failed` or `skipped`. Report only what you saw.

Finish with `qa stop`, and end with the summary.
