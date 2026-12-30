import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.inbox.repo import HoldRepo, NewHold
from tests.builders import (
    add_cart_project,
    drive_to_review,
    get_status,
    next_event,
    set_status,
    wait_run,
)
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, resolver_responder, tool_use

STEP = "/api/projects/shop/step"
POLL = "/api/projects/shop/poll"
INCIDENTS = "/api/projects/shop/incidents"
INBOX = "/api/inbox"
LABEL = "factory:needs-human"
ESCALATE = (
    "```json\n"
    + json.dumps({"type": "escalate", "summary": "Tax rule unclear", "ask": "Should totals include tax?"})
    + "\n```"
)
RETRY = "```json\n" + json.dumps({"type": "retry", "stage": "build"}) + "\n```"


def _flow(client: TestClient) -> dict[str, Any]:
    first = client.post(STEP)
    assert first.status_code == 200
    assert first.json()["reason"] == "resolving"
    wait_run(client, first.json()["run"]["id"])
    second = client.post(STEP)
    assert second.status_code == 200
    return second.json()


def _tkt1_number(host: FakeHost) -> int:
    return next(number for number, issue in host.issues.items() if issue.title.startswith("TKT-1:"))


def _tkt1_issue(host: FakeHost) -> Any:
    return host.issues[_tkt1_number(host)]


def _escalation_item(client: TestClient) -> dict[str, Any]:
    return next(item for item in client.get(INBOX).json() if item["kind"] == "escalation")


def _escalated(client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm) -> dict[str, Any]:
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "blocked")
    llm.responder = resolver_responder(settings.skills_dir, ESCALATE)
    return _flow(client)


def _two_resolves(client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm) -> None:
    add_cart_project(client, tmp_path)
    llm.responder = resolver_responder(settings.skills_dir, RETRY)
    for _ in range(3):  # the loop guard: 3 resolver runs since the last plan revision or reply
        set_status(settings, "shop", "TKT-1", "blocked")
        assert _flow(client)["reason"] == "resolved"
    set_status(settings, "shop", "TKT-1", "blocked")


def _limit_escalated(client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm) -> None:
    _two_resolves(client, tmp_path, settings, llm)
    body = client.post(STEP).json()
    assert body["reason"] == "needs_human"


def test_ft_10_1_resolve_limit_escalates(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """FT-10.1 a third blocked incident after two resolver attempts goes to a human without a resolver run."""
    _two_resolves(client, tmp_path, settings, llm)
    body = client.post(STEP).json()
    incidents = client.get(INCIDENTS).json()
    issue = _tkt1_issue(host)
    assert body["reason"] == "needs_human"
    assert body["run"] is None
    assert incidents[3]["status"] == "needs_human"
    assert incidents[3]["trigger"] == "blocked"
    assert (issue.labels, issue.comments) == (["agent:blocked"], [])  # nothing about being stuck
    assert _escalation_item(client)["ticket"] == "TKT-1"


def test_ft_10_2_escalation_goes_to_the_inbox_not_the_issue(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """FT-10.2 an escalate action puts the question in the Inbox only (no issue comment, no needs-human
    label); the next ticket is planned."""
    body = _escalated(client, tmp_path, settings, llm)
    issue = _tkt1_issue(host)
    assert body["reason"] == "needs_human"
    assert issue.comments == []
    assert LABEL not in issue.labels
    assert _escalation_item(client)["reason"] == "Should totals include tax?"
    nxt = client.post(STEP).json()
    assert nxt["run"]["ticket"] == "TKT-3"


def test_ft_10_4_inbox_continue_resumes_resolver(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """FT-10.4 an escalation is listed in the inbox; Continue with a response resumes the ticket."""
    _limit_escalated(client, tmp_path, settings, llm)
    item = _escalation_item(client)
    assert item["ticket"] == "TKT-1"
    assert item["link"] == f"https://host.example/issues/{_tkt1_number(host)}"
    r = client.post(f"{INBOX}/{item['id']}/continue", json={"response": "Yes, 21% VAT"})
    assert r.status_code == 200
    assert r.json()["reason"] == "resolving"
    assert r.json()["run"]["agent"] == "resolver"
    assert _tkt1_issue(host).comments == []  # the answer stays in Limo
    bundle = (settings.workspaces_dir / "shop" / "work/incidents/TKT-1-5.md").read_text()
    assert "Yes, 21% VAT" in bundle
    assert not any(entry["kind"] == "escalation" for entry in client.get(INBOX).json())


def test_a_done_tickets_escalation_leaves_the_inbox(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """A ticket merged while its escalation waited is done: the escalation leaves the Inbox."""
    _escalated(client, tmp_path, settings, llm)
    assert _escalation_item(client)["ticket"] == "TKT-1"
    set_status(settings, "shop", "TKT-1", "done")
    assert not any(item.get("ticket") == "TKT-1" for item in client.get(INBOX).json())


@pytest.mark.parametrize("settings", [{"runner_tick_s": 0.3}], indirect=True)
@pytest.mark.parametrize("status", ["done", "abandoned"])
def test_a_finished_tickets_waiting_items_are_closed_not_only_hidden(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, status: str
) -> None:
    """A finished ticket's escalation and budget hold are closed for good (with the runner off too), so
    nothing acts on them later; another ticket's hold stays."""
    _escalated(client, tmp_path, settings, llm)
    holds = HoldRepo(settings.db_path)
    project = str(client.get("/api/projects").json()[0]["id"])
    holds.add(NewHold(project, "TKT-1", "budget", "spent"))
    holds.add(NewHold(project, "TKT-3", "budget", "spent"))
    set_status(settings, "shop", "TKT-1", status)
    assert [i["ticket"] for i in client.get(INBOX).json()] == ["TKT-3"]
    deadline = time.monotonic() + 10  # the runner loop's next tick; its switch is off in tests

    def left() -> tuple[set[str], list[str]]:
        return holds.open_tickets(project), [i["status"] for i in client.get(INCIDENTS).json()]

    while left() != ({"TKT-3"}, ["resolved"]) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert left() == ({"TKT-3"}, ["resolved"])


def test_a_merge_tells_open_pages_so_the_inbox_refreshes(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """The merge check moves the ticket to done and sends `ticket.changed`: without it an open Inbox kept
    showing the ticket's items until a reload."""
    add_cart_project(client, tmp_path)
    drive_to_review(client, llm, settings)
    client.post(STEP)  # its MR opens
    host.merge(1)
    with client.stream("GET", "/api/events") as r:
        lines = r.iter_lines()
        assert next(lines) == ": connected"
        assert client.post(POLL).json()["merged"] == ["TKT-1"]
        event = next_event(lines, "ticket.changed")
    assert event["payload"] == {"ticket": "TKT-1", "status": "done"}
    assert event["project_id"]


def test_ft_10_6_one_prior_resolve_is_under_limit(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-10.6 one earlier resolver attempt does not reach the limit, so the ticket is resolved again."""
    add_cart_project(client, tmp_path)
    llm.responder = resolver_responder(settings.skills_dir, RETRY)
    set_status(settings, "shop", "TKT-1", "blocked")
    assert _flow(client)["reason"] == "resolved"
    set_status(settings, "shop", "TKT-1", "blocked")
    assert client.post(STEP).json()["reason"] == "resolving"


def test_ft_10_9_continue_validates_response(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-10.9 Continue on an escalation needs a non-empty response."""
    _limit_escalated(client, tmp_path, settings, llm)
    item = _escalation_item(client)
    missing = client.post(f"{INBOX}/{item['id']}/continue", json={})
    empty = client.post(f"{INBOX}/{item['id']}/continue", json={"response": ""})
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "response_required"
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "validation_error"


def test_ft_10_10_continue_unknown_item(client: TestClient) -> None:
    """FT-10.10 Continue on an unknown inbox id returns 404 hold_not_found."""
    r = client.post(f"{INBOX}/nope/continue", json={"response": "x"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "hold_not_found"


def test_ft_10_11_continue_twice_conflicts(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-10.11 a second Continue on the same escalation returns 409 hold_cleared."""
    _limit_escalated(client, tmp_path, settings, llm)
    item = _escalation_item(client)
    first = client.post(f"{INBOX}/{item['id']}/continue", json={"response": "Yes, 21% VAT"})
    assert first.status_code == 200
    again = client.post(f"{INBOX}/{item['id']}/continue", json={"response": "Yes, 21% VAT"})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "hold_cleared"


def test_ft_10_14_inbox_empty_on_fresh_app(client: TestClient) -> None:
    """FT-10.14 a fresh workspace has an empty inbox."""
    assert client.get(INBOX).json() == []


def _sent_back(client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm) -> dict[str, Any]:
    """TKT-1 built; verify runs and sends it back to Plan (status todo); the next step holds it."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "built")
    llm.script = [
        tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=todo", "build_tries=0"]}),
        final(),
    ]
    run = client.post(STEP).json()["run"]
    assert run["agent"] == "verify"
    wait_run(client, run["id"])
    return client.post(STEP).json()


def _sent_back_escalated(client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm) -> None:
    """The resolver takes the send-back but gives no action: it waits in the Inbox with the choices."""
    body = _sent_back(client, tmp_path, settings, llm)
    wait_run(client, body["run"]["id"])
    assert client.post(STEP).json()["reason"] == "needs_human"


def test_a_verify_send_back_goes_to_the_resolver(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """Verify sending a ticket back to Plan is decided by the resolver, not held for a human."""
    body = _sent_back(client, tmp_path, settings, llm)
    assert (body["reason"], body["run"]["agent"], body["run"]["ticket"]) == ("resolving", "resolver", "TKT-1")


def test_the_resolver_accepts_a_send_back_as_is(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    llm.responder = resolver_responder(
        settings.skills_dir,
        '```json\n{"type": "retry", "stage": "close", "why": "the finding is minor"}\n```',
    )
    body = _sent_back(client, tmp_path, settings, llm)
    wait_run(client, body["run"]["id"])
    assert client.post(STEP).json()["reason"] == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "verified"


def test_an_escalated_send_back_offers_re_plan_retry_build_and_accept(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    _sent_back_escalated(client, tmp_path, settings, llm)
    item = _escalation_item(client)
    assert (item["ticket"], item["choices"]) == ("TKT-1", ["plan", "build", "close"])


def test_accept_as_is_sends_a_sent_back_ticket_to_close(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    _sent_back_escalated(client, tmp_path, settings, llm)
    item = _escalation_item(client)
    llm.script = [final()]
    r = client.post(f"{INBOX}/{item['id']}/retry", json={"stage": "close"})
    assert r.status_code == 200, r.text
    assert (r.json()["run"]["agent"], r.json()["run"]["ticket"]) == ("close", "TKT-1")
    assert not any(entry["kind"] == "escalation" for entry in client.get(INBOX).json())


def test_a_choice_outside_the_offered_ones_is_refused(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    _sent_back_escalated(client, tmp_path, settings, llm)
    item = _escalation_item(client)
    r = client.post(f"{INBOX}/{item['id']}/retry", json={"stage": "verify"})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "no_stage_to_retry")


def test_an_escalation_names_the_run_that_went_wrong(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """A build that ends without moving its ticket on, escalated by the resolver: the Inbox item carries that
    build run's id, so the card can show its full report and failed commands."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    build = client.post(STEP).json()["run"]
    assert build["agent"] == "build"
    wait_run(client, build["id"])
    llm.responder = resolver_responder(settings.skills_dir, ESCALATE)
    assert _flow(client)["reason"] == "needs_human"
    assert _escalation_item(client)["run_id"] == build["id"]
