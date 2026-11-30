from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, write_workspace_file

BOARD = "/api/projects/shop/board"
SEARCH_FEATURE = (
    "Feature: Search\n\n"
    "  @SC-7 @REQ-1\n  Scenario: Typing waits\n    Then the search waits for a debounce\n\n"
    "  @SC-8 @REQ-1\n  Scenario: Sorting\n    Then rows are sorted\n"
)


def _map(name: str, tickets: list[tuple[str, str, str]]) -> str:
    """map.yaml with header `requirement: <name>`; tickets as (id, title, scenario id)."""
    rows = "".join(
        f"  - id: {tid}\n    title: {title}\n    scope: [api]\n    scenarios: [{sc}]\n    depends_on: []\n"
        for tid, title, sc in tickets
    )
    return f"requirement: {name}\ntickets:\n{rows}"


def _setup(client: TestClient, settings: Settings, tmp_path: Path, files: dict[str, str]) -> None:
    add_cart_project(client, tmp_path)
    for rel, text in files.items():
        write_workspace_file(settings, "shop", rel, text)


def _board(client: TestClient, **params: str) -> dict[str, Any]:
    r = client.get(BOARD, params=params)
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def _ids(body: dict[str, Any], name: str) -> list[str]:
    feature = next(f for f in body["features"] if f["name"] == name)
    return [t["id"] for t in feature["tickets"]]


TWO_REQS = {
    "work/RQ-1/map.yaml": _map("RQ-1", [("TKT-1", "Runner works", "SC-1")]),
    "work/RQ-2/map.yaml": _map("RQ-2", [("TKT-20", "Projects page lists projects", "SC-2")]),
}


def test_ft_205_1_requirement_keeps_only_that_map(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-205.1 requirement=RQ-2 keeps only the RQ-2 map (SC-101)."""
    _setup(client, settings, tmp_path, TWO_REQS)
    body = _board(client, requirement="RQ-2")
    assert body["requirements"] == ["RQ-1", "RQ-2", "cart"]
    assert [f["name"] for f in body["features"]] == ["RQ-2"]
    assert _ids(body, "RQ-2") == ["TKT-20"]


def test_ft_205_2_absent_requirement_shows_all(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-205.2 without requirement every map is shown (SC-102)."""
    _setup(client, settings, tmp_path, TWO_REQS)
    _board(client, requirement="RQ-2")
    body = _board(client)
    assert [f["name"] for f in body["features"]] == ["RQ-1", "RQ-2", "cart"]
    assert _ids(body, "RQ-1") == ["TKT-1"]
    assert _ids(body, "RQ-2") == ["TKT-20"]


def test_ft_205_3_text_matches_title_ignoring_case(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-205.3 text matches the ticket title case-insensitively (SC-103)."""
    _setup(
        client,
        settings,
        tmp_path,
        {
            "work/RQ-1/map.yaml": _map(
                "RQ-1",
                [
                    ("TKT-16", "A runner switch in the UI turns the runner on and off", "SC-1"),
                    ("TKT-15", "Cost view shows the four totals", "SC-2"),
                ],
            )
        },
    )
    body = _board(client, text="RUNNER SWITCH")
    assert _ids(body, "RQ-1") == ["TKT-16"]
    assert _ids(body, "cart") == []


def test_ft_205_4_text_matches_plan_file(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    """FT-205.4 text matches the ticket's plan file (SC-104)."""
    _setup(
        client,
        settings,
        tmp_path,
        {
            "work/RQ-1/map.yaml": _map(
                "RQ-1", [("TKT-30", "Search box", "SC-1"), ("TKT-31", "Sort order", "SC-2")]
            ),
            "work/RQ-1/plans/TKT-30.md": "Use a debounce of 300 ms\n",
            "work/RQ-1/plans/TKT-31.md": "No delay\n",
        },
    )
    body = _board(client, text="Debounce")
    assert _ids(body, "RQ-1") == ["TKT-30"]


def test_ft_205_5_text_matches_scenario_block(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    """FT-205.5 text matches the Gherkin block of the ticket's scenario (SC-104)."""
    _setup(
        client,
        settings,
        tmp_path,
        {
            "work/RQ-1/map.yaml": _map(
                "RQ-1", [("TKT-32", "Search box", "SC-7"), ("TKT-33", "Sort order", "SC-8")]
            ),
            "work/RQ-1/features/search.feature": SEARCH_FEATURE,
        },
    )
    body = _board(client, text="DEBOUNCE")
    assert _ids(body, "RQ-1") == ["TKT-32"]


def test_ft_205_6_text_over_200_chars_is_validation_error(client: TestClient, tmp_path: Path) -> None:
    """FT-205.6 text over 200 characters is 422 validation_error (OP-1:validation)."""
    add_cart_project(client, tmp_path)
    r = client.get(BOARD, params={"text": "x" * 201})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_ft_205_7_bad_requirement_id_is_validation_error(client: TestClient, tmp_path: Path) -> None:
    """FT-205.7 requirement with a space or slash is 422 validation_error (OP-1:validation)."""
    add_cart_project(client, tmp_path)
    r = client.get(BOARD, params={"requirement": "RQ 2/x"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_ft_205_8_unknown_project_is_not_found(client: TestClient) -> None:
    """FT-205.8 filters on an unknown project give 404 project_not_found (OP-1:not-found)."""
    r = client.get("/api/projects/nope/board", params={"requirement": "RQ-1", "text": "x"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "project_not_found"


def test_ft_205_9_unknown_requirement_gives_no_features(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-205.9 unknown requirement: no features, all requirements still listed (OP-1:not-found)."""
    _setup(client, settings, tmp_path, TWO_REQS)
    body = _board(client, requirement="RQ-9")
    assert body["features"] == []
    assert body["requirements"] == ["RQ-1", "RQ-2", "cart"]


def test_ft_205_10_blank_text_is_no_filter(client: TestClient, tmp_path: Path) -> None:
    """FT-205.10 text of only spaces means no text filter (OP-1:boundary)."""
    add_cart_project(client, tmp_path)
    body = _board(client, text="   ")
    assert _ids(body, "cart") == ["TKT-1", "TKT-2", "TKT-3"]


def test_ft_205_11_text_of_200_chars_is_accepted(client: TestClient, tmp_path: Path) -> None:
    """FT-205.11 text of exactly 200 characters is accepted and matches nothing (OP-1:boundary)."""
    add_cart_project(client, tmp_path)
    body = _board(client, text="x" * 200)
    assert [f["name"] for f in body["features"]] == ["cart"]
    assert _ids(body, "cart") == []
