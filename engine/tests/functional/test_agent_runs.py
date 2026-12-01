import json
from pathlib import Path

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, drive_to_review, set_status, wait_run
from tests.fakes.llm import FakeLlm, resolver_responder

RUNS = "/api/agent-runs"


def test_agent_runs_empty_on_a_fresh_install(client: TestClient) -> None:
    """A fresh install (no project, no ticket yet, so fx never made its tickets table) lists no runs."""
    r = client.get(f"{RUNS}?limit=100")
    assert (r.status_code, r.json()) == (200, [])
    assert client.get("/api/agent-cards").status_code == 200


def test_agent_runs_newest_first_with_result_and_cost(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """The run list is newest first; each stage run says which status it moved the ticket from and to."""
    add_cart_project(client, tmp_path)
    drive_to_review(client, llm, settings)
    body = client.get(RUNS).json()
    assert [r["agent"] for r in body] == ["close", "verify", "build", "plan"]
    assert [r["result"] for r in body] == [
        "verified → review",
        "built → verified",
        "planned → built",
        "todo → planned",
    ]
    assert {r["outcome"] for r in body} == {"moved"}
    assert all(r["ticket"] == "TKT-1" and r["cost"] == "0.000000" for r in body)
    assert [r["agent"] for r in client.get(RUNS, params={"limit": 1}).json()] == ["close"]


def test_agent_runs_resolver_action_and_validation(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """A resolver run shows the action it took; limit outside 1..500 is a validation error."""
    add_cart_project(client, tmp_path)
    retry = "```json\n" + json.dumps({"type": "retry", "stage": "build"}) + "\n```"
    llm.responder = resolver_responder(settings.skills_dir, retry)
    set_status(settings, "shop", "TKT-1", "blocked")
    wait_run(client, client.post("/api/projects/shop/step").json()["run"]["id"])
    client.post("/api/projects/shop/step")
    first = client.get(RUNS).json()[0]
    assert (first["agent"], first["result"], first["outcome"]) == ("resolver", "retry build", "done")
    assert client.get(RUNS, params={"limit": 0}).status_code == 422
