from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.llm.ports import LlmError
from tests.builders import add_cart_project, drive_to_review, get_status, set_auto_merge, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, stage_responder


def step(client: TestClient) -> Any:
    r = client.post("/api/projects/shop/step")
    assert r.status_code == 200
    return r.json()


def set_mode(client: TestClient, mode: str) -> Any:
    return client.put("/api/projects/shop/approval-mode", json={"approval_mode": mode})


def approval(client: TestClient) -> Any:
    return client.get("/api/projects/shop/tickets/TKT-1/approval")


def poll(client: TestClient) -> Any:
    r = client.post("/api/projects/shop/poll")
    assert r.status_code == 200
    return r.json()


def hold_after_verify(client: TestClient, settings: Settings, llm: FakeLlm) -> dict[str, Any]:
    set_mode(client, "manual")
    set_status(settings, "shop", "TKT-1", "built")
    llm.responder = stage_responder(settings.skills_dir)
    run = step(client)["run"]
    assert run["agent"] == "verify"
    assert run["ticket"] == "TKT-1"
    wait_run(client, run["id"])
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    return run


def prompt_calls(llm: FakeLlm, settings: Settings, agent: str) -> int:
    prompt = (settings.skills_dir / agent / "SKILL.md").read_text()
    return sum(1 for r in llm.requests if r.system == prompt)


def test_ft_203_1_switch_to_auto_keeps_held_ticket(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-203.1 SC-94 OP-1:happy OP-1:invalid-state"""
    add_cart_project(client, tmp_path)
    held = hold_after_verify(client, settings, llm)
    r = set_mode(client, "auto")
    assert r.status_code == 200
    assert r.json() == {"approval_mode": "auto"}
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    s = step(client)
    if s["run"] is not None:
        wait_run(client, s["run"]["id"])
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    a = approval(client)
    assert a.status_code == 200
    body = a.json()
    assert body["stage"] == "verify"
    assert body["run_id"] == held["id"]
    assert body["result_status"] == "verified"
    assert s["run"] is None or s["run"]["ticket"] != "TKT-1"
    assert prompt_calls(llm, settings, "close") == 0


def test_ft_203_2_repeated_switch_to_auto_is_idempotent(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-203.2 OP-1:idempotency"""
    add_cart_project(client, tmp_path)
    held = hold_after_verify(client, settings, llm)
    for _ in range(2):
        r = set_mode(client, "auto")
        assert r.status_code == 200
        assert r.json() == {"approval_mode": "auto"}
    r = client.get("/api/projects/shop/approval-mode")
    assert r.json() == {"approval_mode": "auto"}
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    a = approval(client)
    assert a.status_code == 200
    assert a.json()["run_id"] == held["id"]


@pytest.mark.parametrize("fail", [True, False], ids=["llm-error", "no-status-change"])
def test_ft_203_3_failed_stage_run_is_never_held(
    fail: bool, client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-203.3 SC-95 OP-2:invalid-state OP-2:external-failure"""
    add_cart_project(client, tmp_path)
    set_mode(client, "manual")
    set_status(settings, "shop", "TKT-1", "planned")
    if fail:
        llm.fail_with = LlmError("down")
    run = step(client)["run"]
    assert run["agent"] == "build"
    assert run["ticket"] == "TKT-1"
    done = wait_run(client, run["id"])
    assert done["status"] == ("failed" if fail else "succeeded")
    llm.fail_with = None
    nxt = step(client)
    assert get_status(settings, "shop", "TKT-1") == "planned"
    a = approval(client)
    assert a.status_code == 404
    assert a.json()["error"]["code"] == "approval_not_found"
    assert nxt["reason"] == "resolving"
    assert nxt["run"]["agent"] == "resolver"
    incidents = client.get("/api/projects/shop/incidents").json()
    assert len(incidents) == 1
    assert incidents[0]["ticket"] == "TKT-1"
    assert incidents[0]["trigger"] == ("crash" if fail else "no-transition")
    assert incidents[0]["status"] == "open"


def test_ft_203_4_manual_review_ticket_ships_then_poll_merges(
    client: TestClient, settings: Settings, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    """FT-203.4 SC-96 OP-2:happy OP-3:happy OP-3:invalid-state"""
    add_cart_project(client, tmp_path)
    set_auto_merge(client)
    drive_to_review(client, llm, settings)
    set_mode(client, "manual")
    s = step(client)
    assert s["reason"] == "shipped"
    assert get_status(settings, "shop", "TKT-1") == "review"
    a = approval(client)
    assert a.status_code == 404
    assert a.json()["error"]["code"] == "approval_not_found"
    assert ("open_merge_request", "limo/TKT-1") in host.calls
    assert ("enable_auto_merge", 1) in host.calls
    assert not any(name == "merge" for name, _ in host.calls)
    first = poll(client)
    assert first == {
        "merged": [],
        "changes_requested": [],
        "commented": [],
        "waiting": [],
        "capped": [],
        "unparked": [],
        "retried": [],
        "triage": [],
    }
    assert get_status(settings, "shop", "TKT-1") == "review"
    host.approve(1)
    host.merge(1)
    second = poll(client)
    assert second["merged"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "done"


def test_ft_203_5_repeated_manual_step_does_not_reship(
    client: TestClient, settings: Settings, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    """FT-203.5 OP-2:idempotency"""
    add_cart_project(client, tmp_path)
    drive_to_review(client, llm, settings)
    set_mode(client, "manual")
    assert step(client)["reason"] == "shipped"
    s = step(client)
    if s["run"] is not None:
        wait_run(client, s["run"]["id"])
    assert s["reason"] != "shipped"
    assert host.calls.count(("open_merge_request", "limo/TKT-1")) == 1
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert s["run"] is None or s["run"]["ticket"] != "TKT-1"
