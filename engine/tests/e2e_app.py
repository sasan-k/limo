"""Engine for the UI e2e tests: the real app on 127.0.0.1:8701 with fake Claude API and fake repo host,
seeded with project `shop` (cart map from tests.builders).
`python -m tests.e2e_app --openapi` prints the OpenAPI document instead (used by `mise run gen:api`)."""

import json
import sys
import tempfile
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient

from limo.app import Deps, create_app
from limo.config import Settings
from limo.executor.local import LocalExecutor
from limo.llm.ports import LlmResponse
from tests.builders import add_cart_project, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

PORT = 8701
CONTEXT = {
    "context/INDEX.md": "# Shop — Context Index\n\n## Stack\nPython · FastAPI\n",
    "context/code-rules.md": "# Code rules\n- functions ≤ 40 lines\n",
    "context/adr/ADR-1.md": "# ADR-1: FastAPI engine\nstatus: accepted\n",
    "context/questions.md": "# Questions (context)\n- Q-1 Which database? — blocks: none\n",
}


def build_app(seed: bool = True) -> FastAPI:
    data_dir = Path(tempfile.mkdtemp(prefix="limo-e2e-"))
    settings = Settings(data_dir=data_dir, agent_backend="api", runner_on_start=False, _env_file=None)
    llm = FakeLlm()
    deps = Deps(executor=LocalExecutor(path_prefix=settings.scripts_dir), llm=llm, host=FakeHost())
    app = create_app(settings, deps)
    if seed:
        client = TestClient(app)
        add_cart_project(client, data_dir / "repos", extra=CONTEXT, queue=False)
        client.post("/api/projects/shop/requirements", json={"body": "# Bulk import\nImport carts from CSV."})
        seed_proof(client, llm, settings, data_dir)
    return app


PAGE = """<title>Shop</title><body style="font: 20px system-ui; padding: 40px"><h1>Cart</h1>
<button onclick="total.textContent = '$6.00'">Add two apples</button><p>Total: <b id="total">$0.00</b></p>"""
SCRIPT = """export default async ({ page, step, shot }) => {
  await page.goto("/cart.html");
  await step("Add two apples");
  await page.getByRole("button", { name: "Add two apples" }).click();
  await page.getByText("$6.00").waitFor();
  await step("The total is $6.00");
  await shot("total");
};
"""
VERDICT = {
    "result": "passed",
    "summary": "Adding two apples now shows a total of $6.00.",
    "checks": [
        {
            "title": "Adding two apples shows $6.00",
            "result": "passed",
            "note": "Opened the cart, pressed Add two apples: the total went from $0.00 to $6.00.",
            "evidence": ["cart.webm", "cart-total.png"],
        },
        {
            "title": "The page answers",
            "result": "passed",
            "note": "The cart page comes back with 200.",
            "evidence": ["get-cart.json"],
        },
    ],
}


def seed_proof(client: TestClient, llm: FakeLlm, settings: Settings, data_dir: Path) -> None:
    """Project `cafe`: TKT-1 built, tried by a scripted QA with the real tools (server, curl, browser and its
    video) and documented; it waits for a person's approval."""
    add_cart_project(client, data_dir / "repos", name="cafe", extra=CONTEXT, queue=False)
    for ticket, status in (("TKT-1", "planned"), ("TKT-2", "abandoned"), ("TKT-3", "abandoned")):
        set_status(settings, "cafe", ticket, status)

    def run(*argv: str) -> LlmResponse:
        return tool_use("run_command", {"argv": list(argv)})

    def write(path: str, content: str) -> LlmResponse:
        return tool_use("write_file", {"path": path, "content": content})

    url, server = "http://127.0.0.1:8702", ["python3", "-m", "http.server", "8702", "--bind", "127.0.0.1"]
    qa = "work/qa/TKT-1/1"
    llm.script = [
        write("cart.html", PAGE),
        run("fx", "set", "work", "TKT-1", "status=built"),
        final("Built the cart total."),
        run("qa", "serve", "shop", "--url", f"{url}/cart.html", "--", *server),
        run("qa", "http", "get-cart", f"{url}/cart.html"),
        write(f"{qa}/scripts/cart.mjs", SCRIPT),
        run("qa", "browser", "cart", f"{qa}/scripts/cart.mjs", "--base", url),
        write(f"{qa}/result.json", json.dumps(VERDICT)),
        run("qa", "check"),
        final("Adding two apples now shows a total of $6.00."),
        write("README.md", "# Cafe\nThe cart shows the total as you add items.\n"),
        write("work/reports/TKT-1-docs.md", "result: updated\nThe README now says the cart shows a total.\n"),
        final("The README now says the cart shows a total."),
    ]
    for _ in range(6):
        started = client.post("/api/projects/cafe/step").json()["run"]
        if started is not None:
            done = wait_run(client, started["id"], 30)
            assert done["status"] == "succeeded", done["error"]


def main() -> None:
    app = build_app(seed="--openapi" not in sys.argv)
    if "--openapi" in sys.argv:
        print(json.dumps(app.openapi(), indent=2))
        return
    uvicorn.run(app, host="127.0.0.1", port=PORT)


if __name__ == "__main__":
    main()
