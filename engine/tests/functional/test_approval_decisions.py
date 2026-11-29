import threading
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.llm.ports import LlmRequest, LlmResponse
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, stage_responder

BASE = "/api/projects/shop/features/cart/tickets"


def step(client: TestClient) -> Any:
    r = client.post("/api/projects/shop/features/cart/step")
    assert r.status_code == 200
    return r.json()


def set_mode(client: TestClient, mode: str) -> Any:
    return client.put("/api/projects/shop/approval-mode", json={"approval_mode": mode})


def approval(client: TestClient, ticket: str = "TKT-1") -> Any:
    return client.get(f"{BASE}/{ticket}/approval")


def approve(client: TestClient, ticket: str = "TKT-1") -> Any:
    return client.post(f"{BASE}/{ticket}/approve")


def reject(client: TestClient, note: str, ticket: str = "TKT-1") -> Any:
    return client.post(f"{BASE}/{ticket}/reject", json={"note": note})


def error(r: Any, status: int, code: str) -> None:
    assert r.status_code == status
    assert r.json()["error"]["code"] == code


def hold_after(client: TestClient, settings: Settings, llm: FakeLlm, start: str) -> dict[str, Any]:
    assert set_mode(client, "manual").status_code == 200
    if start != "todo":
        set_status(settings, "shop", "TKT-1", start)
    llm.responder = stage_responder(settings.skills_dir)
    run_id = step(client)["run"]["id"]
    run = wait_run(client, run_id)
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    return run


def first_calls(llm: FakeLlm, settings: Settings, agent: str) -> list[str]:
    prompt = (settings.skills_dir / agent / "SKILL.md").read_text()
    return [
        str(r.messages[0]["content"]) for r in llm.requests if r.system == prompt and len(r.messages) == 1
    ]


def test_ft_202_1_approve_a_held_plan_starts_build(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-202.1 Approving a held plan sets the ticket to planned and starts the build stage."""
    add_cart_project(client, tmp_path)
    hold_after(client, settings, llm, "todo")
    llm.responder = None
    r = approve(client)
    assert r.status_code == 200
    assert r.json()["reason"] == "started"
    run = r.json()["run"]
    assert run["agent"] == "build"
    assert run["ticket"] == "TKT-1"
    wait_run(client, run["id"])
    assert get_status(settings, "shop", "TKT-1") == "planned"
    error(approval(client), 404, "approval_not_found")


def test_ft_202_2_approve_a_held_review_ships(  # noqa: PLR0913
    client: TestClient, settings: Settings, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    """FT-202.2 Approving a held close sets the ticket to review and ships it."""
    add_cart_project(client, tmp_path)
    hold_after(client, settings, llm, "verified")
    r = approve(client)
    assert r.status_code == 200
    assert r.json()["reason"] == "shipped"
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert ("open_merge_request", "limo/cart/TKT-1") in host.calls
    error(approval(client), 404, "approval_not_found")


def test_ft_202_3_reject_reruns_the_stage_with_the_note(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-202.3 Rejecting a held build reruns build on the next step with the note as its task."""
    add_cart_project(client, tmp_path)
    hold_after(client, settings, llm, "planned")
    r = reject(client, "Missing the empty-cart case")
    assert r.status_code == 200
    assert r.json()["reason"] == "started"
    run = r.json()["run"]
    assert (run["agent"], run["ticket"], run["attempt"]) == ("build", "TKT-1", 2)
    assert run["note"] == "Missing the empty-cart case"
    assert wait_run(client, run["id"])["status"] == "succeeded"
    last = step(client)
    if last["run"] is not None:
        wait_run(client, last["run"]["id"])
    assert last["run"] is None or (last["run"]["agent"], last["run"]["ticket"]) != ("build", "TKT-1")
    assert any("note: Missing the empty-cart case" in c for c in first_calls(llm, settings, "build"))
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    pending = approval(client).json()
    assert pending["stage"] == "build"
    assert pending["attempt"] == 2
    inbox = [i for i in client.get("/api/inbox").json() if i["ticket"] == "TKT-1"]
    assert [(i["kind"], i["stage"]) for i in inbox] == [("approval", "build")]
    assert client.get("/api/projects/shop/features/cart/incidents").json() == []


@pytest.mark.parametrize("body", [{"note": ""}, {"note": "   "}, {}, {"note": "x", "extra": 1}])
def test_ft_202_4_reject_refuses_an_invalid_body(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path, body: dict[str, Any]
) -> None:
    """FT-202.4 A reject with an invalid body is refused and the ticket stays awaiting approval."""
    add_cart_project(client, tmp_path)
    hold_after(client, settings, llm, "planned")
    error(client.post(f"{BASE}/TKT-1/reject", json=body), 422, "validation_error")
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    r = approval(client)
    assert r.status_code == 200
    assert r.json()["attempt"] == 1


@pytest.mark.parametrize("fail", [False, True], ids=["ok", "host-down"])
def test_ft_202_5_reject_at_the_attempt_limit_escalates(  # noqa: PLR0913
    client: TestClient,
    settings: Settings,
    llm: FakeLlm,
    host: FakeHost,
    tmp_path: Path,
    fail: bool,
) -> None:
    """FT-202.5 A reject at the attempt limit escalates the ticket; a failed host call leaves it escalated."""
    add_cart_project(client, tmp_path)
    hold_after(client, settings, llm, "planned")
    for note, attempt in (("one", 2), ("two", 3)):
        r = reject(client, note)
        assert r.status_code == 200
        assert r.json()["reason"] == "started"
        assert r.json()["run"]["attempt"] == attempt
        wait_run(client, r.json()["run"]["id"])
        assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    if fail:
        host.fail_next = {"add_issue_label"}
    r = reject(client, "Still wrong")
    if fail:
        error(r, 502, "host_error")
    else:
        assert r.status_code == 200
        assert r.json()["reason"] == "needs_human"
        assert r.json()["run"] is None
    stepped = step(client)
    assert stepped["run"] is None or stepped["run"]["ticket"] != "TKT-1"
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    assert any(i["ticket"] == "TKT-1" and i["kind"] == "escalation" for i in client.get("/api/inbox").json())
    incidents = client.get("/api/projects/shop/features/cart/incidents").json()
    assert len(incidents) == 1
    assert incidents[0]["trigger"] == "limits"
    assert incidents[0]["status"] == "needs_human"
    if not fail:
        assert any("factory:needs-human" in issue.labels for issue in host.issues.values())
    assert len(first_calls(llm, settings, "build")) == 3


def test_ft_202_6_decisions_on_a_ticket_not_awaiting_approval_conflict(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-202.6 Approve and reject return 409 when the ticket is not awaiting approval."""
    add_cart_project(client, tmp_path)
    assert set_mode(client, "manual").status_code == 200
    error(approve(client), 409, "not_awaiting_approval")
    error(reject(client, "x"), 409, "not_awaiting_approval")
    assert get_status(settings, "shop", "TKT-1") == "todo"


def test_ft_202_7_second_decision_on_a_decided_approval_conflicts(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-202.7 A second approve or reject on an already decided approval returns 409."""
    add_cart_project(client, tmp_path)
    hold_after(client, settings, llm, "todo")
    llm.responder = None
    r = approve(client)
    assert r.status_code == 200
    wait_run(client, r.json()["run"]["id"])
    error(approve(client), 409, "not_awaiting_approval")
    error(reject(client, "x"), 409, "not_awaiting_approval")
    assert len(first_calls(llm, settings, "build")) == 1
    assert get_status(settings, "shop", "TKT-1") == "planned"


def test_ft_202_8_second_decision_after_a_reject_conflicts(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-202.8 A second reject or approve after a reject returns 409 while the rerun is pending."""
    add_cart_project(client, tmp_path)
    hold_after(client, settings, llm, "planned")
    llm.responder = None
    r = reject(client, "x")
    assert r.status_code == 200
    assert r.json()["reason"] == "started"
    wait_run(client, r.json()["run"]["id"])
    error(reject(client, "x"), 409, "not_awaiting_approval")
    error(approve(client), 409, "not_awaiting_approval")
    assert len(first_calls(llm, settings, "build")) == 2
    assert get_status(settings, "shop", "TKT-1") == "planned"


def test_ft_202_9_decisions_validate_and_find_the_project(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-202.9 Decisions return 404 for an unknown project and 422 for an invalid feature or ticket."""
    add_cart_project(client, tmp_path)
    error(client.post("/api/projects/nope/features/cart/tickets/TKT-1/approve"), 404, "project_not_found")
    error(
        client.post("/api/projects/nope/features/cart/tickets/TKT-1/reject", json={"note": "x"}),
        404,
        "project_not_found",
    )
    error(approve(client, "TKT-x"), 422, "validation_error")
    error(reject(client, "x", "TKT-x"), 422, "validation_error")
    error(client.post("/api/projects/shop/features/Cart/tickets/TKT-1/approve"), 422, "validation_error")


def test_ft_202_10_reject_note_is_limited_to_500_characters(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-202.10 A reject note over 500 characters is refused; one of exactly 500 is accepted."""
    add_cart_project(client, tmp_path)
    hold_after(client, settings, llm, "planned")
    error(reject(client, "x" * 501), 422, "validation_error")
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    r = reject(client, "x" * 500)
    assert r.status_code == 200
    assert r.json()["reason"] == "started"
    assert len(r.json()["run"]["note"]) == 500


def test_ft_202_11_reject_while_a_run_is_active_reports_run_active(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-202.11 A reject while another run is active is not started; the rerun starts on the next step."""
    add_cart_project(client, tmp_path)
    hold_after(client, settings, llm, "planned")
    inner = stage_responder(settings.skills_dir)
    plan_prompt = (settings.skills_dir / "plan" / "SKILL.md").read_text()
    release = threading.Event()

    def respond(request: LlmRequest) -> LlmResponse:
        if request.system == plan_prompt and len(request.messages) == 1:
            release.wait(5)
        return inner(request)

    llm.responder = respond
    other = step(client)["run"]
    try:
        r = reject(client, "Rename the endpoint")
    finally:
        release.set()
    assert r.status_code == 200
    assert r.json()["reason"] == "run_active"
    assert r.json()["run"] is None
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    wait_run(client, other["id"])
    last = step(client)
    assert last["reason"] == "started"
    assert (last["run"]["agent"], last["run"]["ticket"], last["run"]["attempt"]) == ("build", "TKT-1", 2)
    assert last["run"]["note"] == "Rename the endpoint"
