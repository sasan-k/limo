from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.common.constants import TICKET_STATUSES
from limo.config import Settings
from tests.builders import add_cart_project, set_status, write_workspace_file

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
        "depends_on": ["TKT-2"],
        "build_tries": 0,
        "plan_tries": 0,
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
