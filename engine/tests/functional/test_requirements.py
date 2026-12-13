"""Requirement documents: intake, the manual Create tickets spec run, its limits, questions and status."""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from limo.llm.ports import LlmRequest, LlmResponse, LlmUsage
from tests.builders import add_cart_project, set_status, start_and_wait, wait_run, write_workspace_file
from tests.fakes.llm import FakeLlm, final, final_with, tool_use

REQS = "/api/projects/shop/requirements"
QUESTIONS = "# Open Questions\n\n## Q-1 [open] Which currency?\n- blocks: SC-4\n- options: A: EUR · B: USD\n"
TAX_REQS = "# RQ-2 — Tax on the cart\n- REQ-4 [F] the cart shows tax\n"
TAX_FEATURE = "Feature: Tax\n\n  @SC-4 @REQ-4\n  Scenario: Tax is shown\n    Given a cart\n"
TAX_MAP = (
    "requirement: RQ-2\ntickets:\n  - id: TKT-4\n    title: Tax is shown\n    scope: [api]\n"
    "    scenarios: [SC-4]\n    depends_on: []\n"
)


def _write(path: str, content: str, tool_id: str = "tu_1") -> LlmResponse:
    return tool_use("write_file", {"path": path, "content": content}, tool_id)


def _ticket_outputs() -> list[LlmResponse]:
    folder = "work/requirements/RQ-2"
    return [
        _write(f"{folder}/questions.md", "# Open Questions — RQ-2\n<!-- none -->\n", "tu_0"),
        _write(f"{folder}/reqs.md", TAX_REQS, "tu_1"),
        _write(f"{folder}/scenarios/tax.feature", TAX_FEATURE, "tu_2"),
        _write(f"{folder}/map.yaml", TAX_MAP, "tu_3"),
        final(),
    ]


def _create(client: TestClient, body: str = "Show tax on the cart.\nIn EUR.") -> dict[str, Any]:
    r = client.post(REQS, json={"body": body})
    assert r.status_code == 201
    return dict(r.json())


def _spec(client: TestClient, rq: str = "RQ-2") -> dict[str, Any]:
    r = client.post(f"{REQS}/{rq}/spec")
    assert r.status_code == 202
    return wait_run(client, r.json()["id"])


def _status(client: TestClient, rq: str = "RQ-2") -> str:
    return str(client.get(f"{REQS}/{rq}").json()["status"])


def test_intake_saves_a_new_requirement_document(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """Intake takes only a body; it becomes RQ-n/request.md with status new, titled by its first line."""
    add_cart_project(client, tmp_path)
    body = _create(client, "# Tax on the cart\nShow tax.")
    assert body["id"] == "RQ-2"  # RQ-1 already exists on disk
    assert body["status"] == "new"
    assert body["title"] == "Tax on the cart"
    request = (settings.workspaces_dir / "shop" / "work/requirements/RQ-2/request.md").read_text()
    assert request.startswith("---\nid: RQ-2\ncreated: ")
    assert request.endswith("---\n# Tax on the cart\nShow tax.\n")
    listed = client.get(REQS).json()
    assert [(r["id"], r["status"]) for r in listed] == [("RQ-2", "new")]
    detail = client.get(f"{REQS}/RQ-2").json()
    assert detail["body"] == "# Tax on the cart\nShow tax.\n"
    assert detail["files"] == []
    assert detail["runs"] == []


def test_new_requirement_can_be_edited_and_deleted(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    _create(client)
    r = client.put(f"{REQS}/RQ-2", json={"body": "Show VAT."})
    assert r.status_code == 200
    assert r.json()["title"] == "Show VAT."
    assert client.delete(f"{REQS}/RQ-2").status_code == 204
    assert client.get(REQS).json() == []
    assert not (settings.workspaces_dir / "shop" / "work/requirements/RQ-2").exists()


def test_invalid_intake_is_rejected(client: TestClient, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    for payload in ({"body": ""}, {"body": "   "}, {}, {"body": "x", "title": "y"}, {"body": "x" * 200_001}):
        r = client.post(REQS, json=payload)
        assert r.status_code == 422, payload
    assert client.get(REQS).json() == []
    r = client.get(f"{REQS}/RQ-9")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "requirement_not_found"


def test_create_tickets_runs_spec_with_the_agreed_preloads(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """Spec starts only from the button, with request.md, context/INDEX.md and the glossary in its prompt."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "context/INDEX.md", "# Index\n- api: context/api.md\n")
    write_workspace_file(settings, "shop", "context/glossary.md", "# Glossary\n- cart: the basket\n")
    _create(client)
    llm.script = _ticket_outputs()
    run = _spec(client)
    assert run["agent"] == "spec"
    assert run["requirement"] == "RQ-2"
    assert run["status"] == "succeeded"
    task = llm.requests[0].messages[0]["content"]
    assert task.startswith("requirement=RQ-2")
    assert '<file path="work/requirements/RQ-2/request.md">' in task
    assert "Show tax on the cart." in task
    assert '<file path="context/INDEX.md">' in task
    assert "- cart: the basket" in task
    detail = client.get(f"{REQS}/RQ-2").json()
    calls = detail["runs"][0]["calls"]
    preloads = [c["target"] for c in calls if c["name"] == "preload"]
    assert preloads == ["work/requirements/RQ-2/request.md", "context/INDEX.md", "context/glossary.md"]
    assert [c["name"] for c in calls if c["name"] != "preload"] == ["write_file"] * 4


def test_spec_with_tickets_is_ticketed_titled_and_on_the_one_board(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    _create(client)
    llm.script = _ticket_outputs()
    _spec(client)
    detail = client.get(f"{REQS}/RQ-2").json()
    assert detail["status"] == "ticketed"
    assert detail["title"] == "Tax on the cart"
    assert [f["path"] for f in detail["files"]] == [
        "map.yaml",
        "questions.md",
        "reqs.md",
        "scenarios/tax.feature",
    ]
    board = client.get("/api/projects/shop/board").json()
    assert [(t["id"], t["requirement"]) for t in board["tickets"]][-1] == ("TKT-4", "RQ-2")
    r = client.put(f"{REQS}/RQ-2", json={"body": "changed"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "requirement_frozen"
    set_status(settings, "shop", "TKT-4", "done")
    assert _status(client) == "done"


def test_spec_may_only_touch_context_and_its_own_folder(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """Reads outside context/ and RQ-n/, writes outside RQ-n/ and the glossary, non-fx commands: refused."""
    add_cart_project(client, tmp_path)
    _create(client)
    llm.script = [
        tool_use("read_file", {"path": "src/cart.py"}, "tu_1"),
        tool_use("read_file", {"path": "work/requirements/RQ-1/map.yaml"}, "tu_2"),
        tool_use("grep", {"pattern": "SECRET"}, "tu_3"),
        _write("src/cart.py", "hacked", "tu_4"),
        tool_use("run_command", {"argv": ["cat", "src/payment.py"]}, "tu_5"),
        _write("context/glossary.md", "# Glossary\n", "tu_6"),
        tool_use("run_command", {"argv": ["fx", "next-ids", "work"]}, "tu_7"),
        final(),
    ]
    run = _spec(client)
    calls = {c["seq"]: c for c in client.get(f"/api/runs/{run['id']}/tool-calls").json()}
    assert [calls[n]["status"] for n in range(1, 8)] == [
        "rejected",
        "rejected",
        "rejected",
        "rejected",
        "rejected",
        "ok",
        "ok",
    ]
    assert calls[7]["summary"].startswith("RQ-3 REQ-")


def test_questions_pause_spec_until_answered_in_the_inbox(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """Open questions go to the inbox; answering the last one resumes spec with the answers loaded."""
    add_cart_project(client, tmp_path)
    _create(client)
    llm.script = [_write("work/requirements/RQ-2/questions.md", QUESTIONS), final()]
    _spec(client)
    assert _status(client) == "questions"
    items = [i for i in client.get("/api/inbox").json() if i["kind"] == "question"]
    assert len(items) == 1
    item = items[0]
    assert (item["requirement"], item["question"], item["reason"]) == ("RQ-2", "Q-1", "Which currency?")
    assert item["detail"] == "A: EUR · B: USD"
    r = client.post(f"/api/inbox/{item['id']}/continue")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "response_required"

    llm.script = _ticket_outputs()
    r = client.post(f"/api/inbox/{item['id']}/continue", json={"response": "EUR"})
    assert r.status_code == 200
    assert r.json()["reason"] == "answered"
    wait_run(client, r.json()["run"]["id"])
    resume_task = llm.requests[-5].messages[0]["content"]
    assert "## Q-1 [answered] Which currency?" in resume_task
    assert "- answer: EUR (source: inbox)" in resume_task
    assert _status(client) == "ticketed"
    assert [i for i in client.get("/api/inbox").json() if i["kind"] == "question"] == []
    r = client.post(f"/api/inbox/{item['id']}/continue", json={"response": "USD"})
    assert r.status_code == 409


def test_failed_spec_can_be_retried_and_one_spec_runs_at_a_time(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    _create(client)
    _create(client, "Second request")
    llm.script = [final()]  # finishes without questions or a map
    _spec(client)
    detail = client.get(f"{REQS}/RQ-2").json()
    assert detail["status"] == "failed"
    assert detail["error"] == "spec finished without questions or a map.yaml"

    def slow(request: LlmRequest) -> LlmResponse:
        import time

        time.sleep(0.3)
        return final()

    llm.responder = slow
    r = client.post(f"{REQS}/RQ-2/spec")
    assert r.status_code == 202
    busy = client.post(f"{REQS}/RQ-3/spec")
    assert busy.status_code == 409
    assert busy.json()["error"]["code"] == "spec_running"
    wait_run(client, r.json()["id"])
    again = client.post(f"{REQS}/RQ-2/spec")
    assert again.status_code == 202
    wait_run(client, again.json()["id"])


def test_the_runner_never_starts_spec(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    for ticket in ("TKT-1", "TKT-2", "TKT-3"):
        set_status(settings, "shop", ticket, "done")
    _create(client)
    r = client.post("/api/projects/shop/step")
    assert r.json() == {"run": None, "reason": "no_ready_ticket"}
    assert _status(client) == "new"


def test_requirement_cost_is_its_spec_runs_plus_every_run_on_its_tickets(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """Cost per requirement document: spec on RQ-2 and plan on its TKT-4 add up; every row names its RQ."""
    add_cart_project(client, tmp_path)
    for model in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"):
        client.put(f"/api/prices/{model}", json={"input": 4, "output": 20})
    _create(client)
    llm.script = [*_ticket_outputs()[:-1], final_with(LlmUsage(250_000, 0))]
    assert _spec(client)["status"] == "succeeded"
    llm.script = [final_with(LlmUsage(500_000, 0))]
    start_and_wait(client, "plan", "TKT-4")
    assert _status(client) == "ticketed"
    costs = client.get("/api/projects/shop/costs").json()
    assert {"agent": "spec", "ticket": "none", "requirement": "RQ-2", "cost": "1.000000"} in costs[
        "per_agent_ticket"
    ]
    assert {"agent": "plan", "ticket": "TKT-4", "requirement": "RQ-2", "cost": "2.000000"} in costs[
        "per_agent_ticket"
    ]
    assert costs["per_requirement"] == [
        {
            "requirement": "RQ-2",
            "title": costs["per_requirement"][0]["title"],
            "status": "ticketed",
            "tickets": ["TKT-4"],
            "cost": "3.000000",
        }
    ]


def test_a_ticket_says_when_it_was_ticketed(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """The ticket's first step has a time: when the spec run that wrote it finished, before any run of it."""
    add_cart_project(client, tmp_path)
    _create(client)
    llm.script = _ticket_outputs()
    spec = _spec(client)
    assert spec["status"] == "succeeded"
    detail = client.get("/api/projects/shop/board/TKT-4").json()
    assert detail["ticketed_at"] == client.get(f"/api/runs/{spec['id']}").json()["finished_at"]
