"""A ticket sent back to Plan: what holds its re-plan, what it says meanwhile, and Re-plan now."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.incidents.service import IncidentService
from tests.builders import add_cart_project, set_status
from tests.functional.test_runner import hold_ticket, post_step, wait_for_run

PLAN = "/api/projects/shop/tickets/{}/plan"


def _under_way(client: TestClient, settings: Settings, tmp_path: Path, status: str) -> None:
    """TKT-1 is `status`; TKT-3 is queued, back in todo with a plan."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", status)
    hold_ticket(settings, "shop", "TKT-1")


def _wait(client: TestClient, ticket: str = "TKT-3") -> str:
    return str(client.get(PLAN.format(ticket)).json()["text"])


def test_a_ticket_in_review_does_not_hold_a_re_plan(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    _under_way(client, settings, tmp_path, "review")
    assert _wait(client) == "Plans again on the runner's next step"
    r = post_step(client).json()
    assert (r["reason"], r["run"]["agent"], r["run"]["ticket"]) == ("started", "plan", "TKT-3")


def test_a_held_re_plan_names_the_ticket_and_re_plan_now_skips_it(
    client: TestClient, settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run gets the resolver's correction as its note, and the ticket stays outside the limit."""
    _under_way(client, settings, tmp_path, "built")
    assert post_step(client).json()["reason"] == "ticket_limit"
    assert _wait(client).startswith("Plans again after TKT-1 (limit: 1 under way)")

    def note(_self: Any, _project: Any, ticket: str, agent: str) -> str:
        return f"{agent} {ticket}: return owners only to owners"

    monkeypatch.setattr(IncidentService, "consume_note", note)
    r = client.post(PLAN.format("TKT-3"))
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert (run["agent"], run["ticket"], run["args"]) == ("plan", "TKT-3", None)
    assert run["note"].startswith("plan TKT-3: return owners only to owners")
    wait_for_run(client, run["id"])
    assert client.get("/api/projects/shop/board/TKT-3").json()["started"] is True


@pytest.mark.parametrize("settings", [{"max_concurrent_tickets": 1}], indirect=True)
def test_without_a_free_slot_re_plan_now_starts_on_a_later_step(
    client: TestClient, settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _under_way(client, settings, tmp_path, "built")
    with monkeypatch.context() as m:
        m.setattr("limo.agents.service.RunService.active_count", lambda _self: 1)
        assert _wait(client) == "Plans again when an agent slot frees up (1 of 1 busy)"
        assert client.post(PLAN.format("TKT-3")).json() == {"run": None, "reason": "run_active"}
    r = post_step(client).json()
    assert (r["run"]["agent"], r["run"]["ticket"]) == ("plan", "TKT-3")


def test_re_plan_now_refuses_what_it_cannot_plan(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """A ticket with no plan yet, one that is not in todo, and one held in the Inbox."""
    _under_way(client, settings, tmp_path, "built")
    codes = [client.post(PLAN.format(t)).json()["error"]["code"] for t in ("TKT-1", "TKT-2")]
    assert codes == ["nothing_to_replan", "nothing_to_replan"]
    assert _wait(client, "TKT-1") == ""
    hold_ticket(settings, "shop", "TKT-3")
    assert client.post(PLAN.format("TKT-3")).json()["error"]["code"] == "ticket_held"
    assert "waits in the Inbox" in _wait(client)


def test_the_board_tells_first_plans_from_re_plans(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path, queue=False)
    for ticket in ("TKT-2", "TKT-3"):
        client.put(f"/api/projects/shop/board/queue/{ticket}")
    board = client.get("/api/projects/shop/board").json()
    assert (board["queued"], board["revisions"]) == (["TKT-2", "TKT-3"], ["TKT-3"])
    replan = [client.get(f"/api/projects/shop/board/{t}").json()["replan"] for t in ("TKT-2", "TKT-3")]
    assert replan == [False, True]
