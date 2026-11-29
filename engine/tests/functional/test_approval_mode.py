import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.llm.ports import LlmError, LlmRequest, LlmResponse
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.llm import FakeLlm, stage_responder


def step(client: TestClient) -> Any:
    r = client.post("/api/projects/shop/features/cart/step")
    assert r.status_code == 200
    return r.json()


def set_mode(client: TestClient, mode: str) -> Any:
    return client.put("/api/projects/shop/approval-mode", json={"approval_mode": mode})


def approval(client: TestClient, ticket: str = "TKT-1") -> Any:
    return client.get(f"/api/projects/shop/features/cart/tickets/{ticket}/approval")


def test_ft_201_1_new_project_runs_in_auto_mode(client: TestClient, tmp_path: Path) -> None:
    """FT-201.1 A new project runs in Auto mode."""
    add_cart_project(client, tmp_path)
    (item,) = [p for p in client.get("/api/projects").json() if p["name"] == "shop"]
    assert item["approval_mode"] == "auto"
    r = client.get("/api/projects/shop/approval-mode")
    assert r.status_code == 200
    assert r.json() == {"approval_mode": "auto"}


def test_ft_201_2_put_sets_manual_mode_and_it_is_read_back(client: TestClient, tmp_path: Path) -> None:
    """FT-201.2 PUT sets the mode; GET and the project list show it."""
    add_cart_project(client, tmp_path)
    r = set_mode(client, "manual")
    assert r.status_code == 200
    assert r.json() == {"approval_mode": "manual"}
    assert client.get("/api/projects/shop/approval-mode").json() == {"approval_mode": "manual"}
    (item,) = [p for p in client.get("/api/projects").json() if p["name"] == "shop"]
    assert item["approval_mode"] == "manual"


@pytest.mark.parametrize("body", [{"approval_mode": "semi"}, {"approval_mode": "manual", "x": 1}, {}])
def test_ft_201_3_invalid_body_is_rejected_and_mode_is_unchanged(
    client: TestClient, tmp_path: Path, body: dict[str, Any]
) -> None:
    """FT-201.3 A body outside the contract is a 422 and changes nothing."""
    add_cart_project(client, tmp_path)
    r = client.put("/api/projects/shop/approval-mode", json=body)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    assert client.get("/api/projects/shop/approval-mode").json() == {"approval_mode": "auto"}


def test_ft_201_4_unknown_project_is_not_found(client: TestClient) -> None:
    """FT-201.4 Unknown project name is a 404 on GET and PUT."""
    r = client.get("/api/projects/nope/approval-mode")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "project_not_found"
    r = client.put("/api/projects/nope/approval-mode", json={"approval_mode": "manual"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "project_not_found"


def test_ft_201_5_repeated_put_is_idempotent(client: TestClient, tmp_path: Path) -> None:
    """FT-201.5 Setting the same mode twice gives the same result."""
    add_cart_project(client, tmp_path)
    for _ in range(2):
        r = set_mode(client, "manual")
        assert r.status_code == 200
        assert r.json() == {"approval_mode": "manual"}
    assert client.get("/api/projects/shop/approval-mode").json() == {"approval_mode": "manual"}


def test_ft_201_6_auto_mode_moves_ticket_on_without_a_hold(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-201.6 In Auto mode a finished stage does not hold the ticket."""
    add_cart_project(client, tmp_path)
    llm.responder = stage_responder(settings.skills_dir)
    run = step(client)["run"]
    assert run["agent"] == "plan"
    assert run["ticket"] == "TKT-1"
    assert wait_run(client, run["id"])["status"] == "succeeded"
    assert get_status(settings, "shop", "TKT-1") == "planned"
    second = step(client)
    assert second["reason"] == "started"
    assert second["run"]["agent"] == "build"
    assert second["run"]["ticket"] == "TKT-1"
    r = approval(client)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "approval_not_found"


def test_ft_201_7_manual_mode_holds_the_ticket_after_a_finished_stage(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-201.7 In Manual mode a stage that reached its result holds the ticket as awaiting_approval."""
    add_cart_project(client, tmp_path)
    set_mode(client, "manual")
    llm.responder = stage_responder(settings.skills_dir)
    run = step(client)["run"]
    assert wait_run(client, run["id"])["status"] == "succeeded"
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    r = approval(client)
    assert r.status_code == 200
    body = r.json()
    assert body["stage"] == "plan"
    assert body["run_id"] == run["id"]
    assert body["result_status"] == "planned"
    assert body["ticket"] == "TKT-1"
    assert body["feature"] == "cart"
    second = step(client)
    if second["run"] is not None:
        wait_run(client, second["run"]["id"])
        assert (second["run"]["agent"], second["run"]["ticket"]) != ("build", "TKT-1")


def test_ft_201_8_held_ticket_does_not_block_an_independent_ticket(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-201.8 A held ticket is skipped by the runner; an independent ready ticket still starts."""
    add_cart_project(client, tmp_path)
    set_mode(client, "manual")
    llm.responder = stage_responder(settings.skills_dir)
    run = step(client)["run"]
    wait_run(client, run["id"])
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    r = step(client)
    assert r["reason"] == "started"
    assert r["run"]["agent"] == "plan"
    assert r["run"]["ticket"] == "TKT-3"
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"


def test_ft_201_9_mode_change_does_not_hold_a_stage_already_running(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-201.9 Switching to Manual while a stage runs does not stop that run; it is held when it finishes."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    inner = stage_responder(settings.skills_dir)
    build_prompt = (settings.skills_dir / "build" / "SKILL.md").read_text()
    release = threading.Event()

    def respond(request: LlmRequest) -> LlmResponse:
        if request.system == build_prompt and len(request.messages) == 1:
            release.wait(5)
        return inner(request)

    llm.responder = respond
    try:
        run_id = step(client)["run"]["id"]
        deadline = time.monotonic() + 5
        while client.get(f"/api/runs/{run_id}").json()["status"] != "running":
            assert time.monotonic() < deadline
            time.sleep(0.02)
        r = set_mode(client, "manual")
        assert r.status_code == 200
        assert client.get(f"/api/runs/{run_id}").json()["status"] == "running"
    finally:
        release.set()
    assert wait_run(client, run_id)["status"] == "succeeded"
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    r = approval(client)
    assert r.status_code == 200
    assert r.json()["stage"] == "build"
    assert r.json()["result_status"] == "built"


@pytest.mark.parametrize("fail", [False, True], ids=["no-status-change", "llm-error"])
def test_ft_201_10_no_hold_when_ticket_not_moved_or_run_failed(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path, fail: bool
) -> None:
    """FT-201.10 A run that did not reach its result, or failed, is not held and the gate adds nothing."""
    add_cart_project(client, tmp_path)
    set_mode(client, "manual")
    if fail:
        llm.fail_with = LlmError("down")
    run = step(client)["run"]
    assert wait_run(client, run["id"])["status"] == ("failed" if fail else "succeeded")
    assert get_status(settings, "shop", "TKT-1") == "todo"
    r = approval(client)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "approval_not_found"


@pytest.mark.parametrize(
    ("start", "agent", "result"),
    [
        ("todo", "plan", "planned"),
        ("planned", "build", "built"),
        ("built", "verify", "verified"),
        ("verified", "close", "review"),
    ],
)
def test_ft_201_11_each_stage_is_held_at_its_result(  # noqa: PLR0913
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path, start: str, agent: str, result: str
) -> None:
    """FT-201.11 Every stage that reaches its result is held with that stage and result."""
    add_cart_project(client, tmp_path)
    set_mode(client, "manual")
    if start != "todo":
        set_status(settings, "shop", "TKT-1", start)
    llm.responder = stage_responder(settings.skills_dir)
    run = step(client)["run"]
    assert run["agent"] == agent
    assert run["ticket"] == "TKT-1"
    wait_run(client, run["id"])
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    r = approval(client)
    assert r.status_code == 200
    assert r.json()["stage"] == agent
    assert r.json()["result_status"] == result
    second = step(client)
    assert second["reason"] != "shipped"
    if second["run"] is not None:
        wait_run(client, second["run"]["id"])
        assert second["run"]["ticket"] != "TKT-1"


def test_ft_201_12_missing_or_invalid_approval_is_reported(client: TestClient, tmp_path: Path) -> None:
    """FT-201.12 No pending approval is a 404; unknown project is a 404; a bad ticket pattern is a 422."""
    add_cart_project(client, tmp_path)
    r = approval(client)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "approval_not_found"
    r = client.get("/api/projects/nope/features/cart/tickets/TKT-1/approval")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "project_not_found"
    r = approval(client, "TKT-x")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
