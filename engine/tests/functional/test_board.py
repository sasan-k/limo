from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.common.constants import TICKET_STATUSES
from limo.config import Settings
from limo.llm.ports import LlmUsage
from tests.builders import add_cart_project, set_status, start_and_wait, write_workspace_file
from tests.fakes.llm import FakeLlm, final_with

TAX_MAP = (
    "requirement: RQ-2\ntickets:\n  - id: TKT-4\n    title: Tax is shown\n    scope: [api]\n"
    "    scenarios: [SC-4]\n    depends_on: [TKT-2]\n"
)


def _tickets(board: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {t["id"]: t for t in board["tickets"]}


def test_ft_13_1_board_lists_every_ticket_with_status_and_dependencies(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-13.1 the board lists the project's tickets with status, dependencies and requirement (SC-43)."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "review")
    r = client.get("/api/projects/shop/board")
    assert r.status_code == 200
    body = r.json()
    assert body["project"] == "shop"
    assert body["statuses"] == list(TICKET_STATUSES)
    tickets = _tickets(body)
    assert list(tickets) == ["TKT-1", "TKT-2", "TKT-3"]
    assert tickets["TKT-1"]["status"] == "review"
    assert tickets["TKT-1"]["title"] == "Cart shows a total"
    assert tickets["TKT-1"]["requirement"] == "RQ-1"
    assert tickets["TKT-1"]["depends_on"] == []
    assert tickets["TKT-2"]["status"] == "todo"
    assert tickets["TKT-2"]["depends_on"] == ["TKT-1"]
    assert tickets["TKT-2"]["build_tries"] == 0
    assert tickets["TKT-2"]["plan_tries"] == 0


def test_ft_13_2_board_of_unknown_project_is_not_found(client: TestClient) -> None:
    """FT-13.2 board of an unknown project is 404 project_not_found."""
    r = client.get("/api/projects/nope/board")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "project_not_found"


def test_ft_13_3_invalid_map_is_map_invalid(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    """FT-13.3 a requirement whose map.yaml cannot be read makes the board 409 map_invalid."""
    add_cart_project(client, tmp_path)
    write_workspace_file(
        settings, "shop", "work/requirements/RQ-2/map.yaml", "tickets:\n  - id: TKT-4\n    bogus: x\n"
    )
    r = client.get("/api/projects/shop/board")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "map_invalid"


def test_ft_13_4_one_board_spans_every_requirement(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-13.4 tickets of every requirement document are on the one board, in RQ order."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/requirements/RQ-3/request.md", "no tickets yet")
    write_workspace_file(settings, "shop", "work/requirements/RQ-2/map.yaml", TAX_MAP)
    r = client.get("/api/projects/shop/board")
    assert r.status_code == 200
    tickets = r.json()["tickets"]
    assert [t["id"] for t in tickets] == ["TKT-1", "TKT-2", "TKT-3", "TKT-4"]
    assert tickets[3] == {
        "id": "TKT-4",
        "title": "Tax is shown",
        "requirement": "RQ-2",
        "status": "todo",
        "scope": ["api"],
        "scenarios": ["SC-4"],
        "depends_on": ["TKT-2"],
        "build_tries": 0,
        "plan_tries": 0,
        "mr": None,
        "issue": None,
        "moved": None,
        "part_of": "",
        "repo": None,
    }


def test_ft_13_5_project_without_requirements_has_an_empty_board(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-13.5 a project with no map.yaml yet shows an empty board, not an error."""
    add_cart_project(client, tmp_path)
    (settings.workspaces_dir / "shop" / "work" / "requirements" / "RQ-1" / "map.yaml").unlink()
    r = client.get("/api/projects/shop/board")
    assert r.status_code == 200
    assert r.json()["tickets"] == []


def test_ft_13_12_ticket_detail_has_scenarios_plan_and_runs(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """FT-13.12 a ticket's detail: map entry and state, its scenarios' Gherkin, its plan and its runs."""
    add_cart_project(client, tmp_path)
    llm.script = [final_with(LlmUsage(10, 5))]
    run = start_and_wait(client, "plan", "TKT-1")
    set_status(settings, "shop", "TKT-1", "planned", "plan_tries=1")
    r = client.get("/api/projects/shop/board/TKT-1")
    assert r.status_code == 200
    body = r.json()
    assert body["ticket"]["status"] == "planned"
    assert body["ticket"]["plan_tries"] == 1
    assert body["ticket"]["scope"] == ["api"]
    assert body["scenarios"] == [
        {"id": "SC-1", "text": "@SC-1 @REQ-1\nScenario: Cart shows a total\n  Given a cart"}
    ]
    assert body["plan"].startswith("# TKT-1")
    assert [x["id"] for x in body["runs"]] == [run["id"]]
    assert body["runs"][0]["agent"] == "plan"
    assert body["runs"][0]["end_status"] == "todo"  # where the run left the ticket (it moved later, by hand)


def test_ft_13_13_ticket_without_plan_or_runs(client: TestClient, tmp_path: Path) -> None:
    """FT-13.13 a ticket not planned yet has no plan and no runs."""
    add_cart_project(client, tmp_path)
    body = client.get("/api/projects/shop/board/TKT-2").json()
    assert body["plan"] is None
    assert body["runs"] == []
    assert [s["id"] for s in body["scenarios"]] == ["SC-2"]


def test_ft_13_14_unknown_ticket_is_not_found(client: TestClient, tmp_path: Path) -> None:
    """FT-13.14 an unknown ticket is 404 ticket_not_found; a malformed id is 422."""
    add_cart_project(client, tmp_path)
    r = client.get("/api/projects/shop/board/TKT-99")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "ticket_not_found"
    assert client.get("/api/projects/shop/board/bogus").status_code == 422


def test_ft_13_15_queue_todo_tickets_and_dequeue(client: TestClient, tmp_path: Path) -> None:
    """FT-13.15 todo tickets dropped on Planned are queued (several, even with open dependencies);
    dragging one back to todo dequeues it. Their status stays todo."""
    add_cart_project(client, tmp_path, queue=False)
    assert client.get("/api/projects/shop/board").json()["queued"] == []
    assert client.put("/api/projects/shop/board/queue/TKT-3").status_code == 200
    r = client.put("/api/projects/shop/board/queue/TKT-2")
    assert r.status_code == 200
    assert r.json()["queued"] == ["TKT-2", "TKT-3"]
    assert _tickets(r.json())["TKT-2"]["status"] == "todo"
    assert client.put("/api/projects/shop/board/queue/TKT-2").json()["queued"] == ["TKT-2", "TKT-3"]
    r = client.delete("/api/projects/shop/board/queue/TKT-3")
    assert r.status_code == 200
    assert r.json()["queued"] == ["TKT-2"]
    assert client.get("/api/projects/shop/board").json()["queued"] == ["TKT-2"]


def test_ft_13_16_queue_refuses_started_or_unknown_tickets(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-13.16 a ticket past todo, unknown, malformed or in an unknown project cannot be queued."""
    add_cart_project(client, tmp_path, queue=False)
    set_status(settings, "shop", "TKT-3", "planned")
    started = client.put("/api/projects/shop/board/queue/TKT-3")
    assert started.status_code == 409
    assert started.json()["error"]["code"] == "ticket_not_todo"
    assert client.put("/api/projects/shop/board/queue/TKT-9").status_code == 404
    assert client.put("/api/projects/shop/board/queue/x").status_code == 422
    assert client.put("/api/projects/nope/board/queue/TKT-1").status_code == 404
    assert client.get("/api/projects/shop/board").json()["queued"] == []


def test_ft_13_17_light_detail_docs_and_review_rounds(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-13.17 `docs=false` leaves out spec, scenarios and plan; /docs returns them; the detail counts the
    MR review rounds (reviewer comment files) and gives the round limit."""
    add_cart_project(client, tmp_path)
    for k in (1, 2):
        write_workspace_file(settings, "shop", f"work/reports/TKT-1-review-{k}.md", "please fix")
    light = client.get("/api/projects/shop/board/TKT-1", params={"docs": "false"}).json()
    assert light["spec"] == "" and light["scenarios"] == [] and light["plan"] is None
    assert light["review_rounds"] == 2
    assert light["review_round_limit"] == settings.review_round_limit
    docs = client.get("/api/projects/shop/board/TKT-1/docs").json()
    assert [s["id"] for s in docs["scenarios"]] == ["SC-1"]
    assert docs["spec"] != ""
    assert client.get("/api/projects/shop/board/TKT-99/docs").status_code == 404
