from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.functional.test_board_filter import BOARD, _board, _ids, _map, _setup

RUNNER_REQS = {
    "work/RQ-1/map.yaml": _map(
        "RQ-1",
        [
            ("TKT-16", "A runner switch in the UI turns the runner on and off", "SC-1"),
            ("TKT-15", "Cost view shows the four totals", "SC-2"),
        ],
    ),
    "work/RQ-4/map.yaml": _map(
        "RQ-4",
        [
            ("TKT-201", "Manual mode holds a ticket as awaiting approval", "SC-3"),
            ("TKT-202", "The runner skips a ticket awaiting approval", "SC-4"),
        ],
    ),
}


def _names(body: dict[str, Any]) -> list[str]:
    return [f["name"] for f in body["features"]]


def test_ft_206_1_unmatched_text_gives_empty_tickets(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-206.1 text that matches nothing keeps every feature with no tickets (SC-105, OP-1:happy)."""
    _setup(client, settings, tmp_path, RUNNER_REQS)
    body = _board(client, text="zzz-no-match")
    assert _names(body) == ["RQ-1", "RQ-4", "cart"]
    assert [t for f in body["features"] for t in f["tickets"]] == []


def test_ft_206_2_requirement_and_text_both_apply(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-206.2 requirement and text together keep only matching tickets of that map (SC-106, OP-1:happy)."""
    _setup(client, settings, tmp_path, RUNNER_REQS)
    body = _board(client, requirement="RQ-1", text="runner")
    assert _names(body) == ["RQ-1"]
    assert _ids(body, "RQ-1") == ["TKT-16"]


def test_ft_206_3_text_from_other_map_does_not_leak(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-206.3 a ticket matching the text but outside the requirement is not shown (SC-106, OP-1:happy)."""
    _setup(client, settings, tmp_path, RUNNER_REQS)
    body = _board(client, requirement="RQ-4", text="runner switch")
    assert _names(body) == ["RQ-4"]
    assert _ids(body, "RQ-4") == []


def test_ft_206_4_invalid_param_is_422_even_with_valid_other(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-206.4 a valid value in one param does not bypass validation of the other (OP-1:validation)."""
    _setup(client, settings, tmp_path, RUNNER_REQS)
    r = client.get(BOARD, params={"requirement": "RQ-1", "text": "x" * 201})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    r = client.get(BOARD, params={"requirement": "RQ 1/x", "text": "runner"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_ft_206_5_unknown_requirement_with_text_gives_no_features(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-206.5 unknown requirement with text: no features, all requirements still listed (OP-1:not-found)."""
    _setup(client, settings, tmp_path, RUNNER_REQS)
    body = _board(client, requirement="RQ-9", text="runner")
    assert body["features"] == []
    assert body["requirements"] == ["RQ-1", "RQ-4", "cart"]


def test_ft_206_6_blank_text_is_requirement_only(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-206.6 blank text with a requirement is a requirement-only filter (SC-106, OP-1:boundary)."""
    _setup(client, settings, tmp_path, RUNNER_REQS)
    body = _board(client, requirement="RQ-1", text="   ")
    assert _names(body) == ["RQ-1"]
    assert _ids(body, "RQ-1") == ["TKT-16", "TKT-15"]


def test_ft_206_7_no_match_inside_requirement_gives_empty(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-206.7 text matching nothing inside the requirement gives no tickets (SC-105, OP-1:boundary)."""
    _setup(client, settings, tmp_path, RUNNER_REQS)
    body = _board(client, requirement="RQ-1", text="zzz-no-match")
    assert _names(body) == ["RQ-1"]
    assert _ids(body, "RQ-1") == []
