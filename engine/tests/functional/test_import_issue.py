"""Import issue: a host issue becomes a requirement; its only ticket adopts the issue (no new one)."""

import time
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from limo.common.errors import Conflict
from limo.config import Settings
from limo.requirements.importing import issue_number
from limo.requirements.service import RequirementService
from tests.builders import add_cart_project, set_status, wait_run, write_workspace_file
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm
from tests.functional.test_issues import POSTS_FEATURE, POSTS_MAP
from tests.functional.test_requirements import _ticket_outputs

IMPORT = "/api/projects/shop/requirements/import"
TWO_TICKETS = (
    POSTS_MAP
    + """  - id: TKT-5
    title: Posts can be deleted
    scope: [api]
    scenarios: [SC-4]
    depends_on: []
"""
)


def _import_held(client: TestClient, number: int) -> None:
    """Import while another requirement's spec runs: the requirement stays new (Create tickets starts it)."""
    busy = Conflict("spec_running", "spec is already running on RQ-9")
    with patch.object(RequirementService, "_start_spec", side_effect=busy):
        assert client.post(IMPORT, json={"issue": str(number)}).status_code == 201


def _step(client: TestClient) -> None:
    r = client.post("/api/projects/shop/step")
    assert r.status_code == 200
    if r.json()["run"] is not None:
        wait_run(client, r.json()["run"]["id"])


def _cart_done(client: TestClient, settings: Settings, tmp_path: Any) -> None:
    """The cart project with its RQ-1 tickets done, so only the imported requirement's tickets sync."""
    add_cart_project(client, tmp_path, queue=False)
    for ticket in ("TKT-1", "TKT-2", "TKT-3"):
        set_status(settings, "shop", ticket, "done")


def _ticket(settings: Settings, map_yaml: str = POSTS_MAP) -> None:
    write_workspace_file(settings, "shop", "work/requirements/RQ-2/map.yaml", map_yaml)
    write_workspace_file(settings, "shop", "work/requirements/RQ-2/scenarios/a.feature", POSTS_FEATURE)


def test_import_issue_makes_a_requirement_from_its_text_and_comments(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("List posts", "Readers want a list of posts.", ["feature"])
    host.issue_reply(number, "Newest first, please.", "alice")
    host.issue_reply(number, "<!-- agent -->\nstatus", "dev")  # the engine's own comment is left out

    r = client.post(IMPORT, json={"issue": f"#{number}"})

    assert r.status_code == 201
    body = r.json()
    assert body["id"] == "RQ-2"
    assert body["status"] == "specifying"  # spec starts at once: the issue is the ticket
    assert body["title"] == "List posts"
    assert body["source"] == {
        "number": number,
        "url": f"https://host.example/issues/{number}",
        "branch": "",
        "pr": 0,
        "pr_url": "",
    }
    detail = client.get("/api/projects/shop/requirements/RQ-2").json()
    assert "Readers want a list of posts." in detail["body"]
    assert "(labels: feature)" in detail["body"]
    assert "**@alice:**\n\nNewest first, please." in detail["body"]
    assert "status" not in detail["body"]


def test_an_edit_keeps_the_source_issue(client: TestClient, host: FakeHost, tmp_path: Any) -> None:
    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("List posts", "text")
    _import_held(client, number)

    r = client.put("/api/projects/shop/requirements/RQ-2", json={"body": "# List posts\n\nbetter text"})

    assert r.status_code == 200
    assert r.json()["source"]["number"] == number


def test_an_issue_is_imported_once(client: TestClient, host: FakeHost, tmp_path: Any) -> None:
    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("List posts")
    assert client.post(IMPORT, json={"issue": str(number)}).status_code == 201

    r = client.post(IMPORT, json={"issue": f"#{number}"})

    assert r.status_code == 409
    assert r.json()["error"]["code"] == "issue_imported"
    assert "RQ-2" in r.json()["error"]["message"]


def test_a_closed_issue_is_not_imported(client: TestClient, host: FakeHost, tmp_path: Any) -> None:
    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("Old")
    host.issues[number].state = "closed"

    r = client.post(IMPORT, json={"issue": str(number)})

    assert r.status_code == 409
    assert r.json()["error"]["code"] == "issue_closed"


def test_an_issue_of_another_repo_or_a_bad_reference_is_refused(
    client: TestClient, host: FakeHost, tmp_path: Any
) -> None:
    add_cart_project(client, tmp_path, queue=False)

    other = client.post(IMPORT, json={"issue": "https://github.com/someone/else/issues/3"})
    nonsense = client.post(IMPORT, json={"issue": "posts please"})

    assert other.status_code == 422
    assert other.json()["error"]["code"] == "issue_other_repo"
    assert nonsense.status_code == 422
    assert not any(call[0] == "get_issue" for call in host.calls)


def test_a_host_failure_is_502_and_makes_nothing(client: TestClient, host: FakeHost, tmp_path: Any) -> None:
    add_cart_project(client, tmp_path, queue=False)

    r = client.post(IMPORT, json={"issue": "42"})  # no such issue

    assert r.status_code == 502
    assert r.json()["error"]["code"] == "host_error"
    assert [rq["id"] for rq in client.get("/api/projects/shop/requirements").json()] == []


def test_the_only_ticket_adopts_the_imported_issue(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    _cart_done(client, settings, tmp_path)
    number = host.add_issue("List posts", "Readers want a list of posts.")
    _import_held(client, number)
    _ticket(settings)
    _step(client)
    assert (host.issues[number].labels, host.issues[number].comments) == ([], [])  # not before planning
    _plans(settings, "TKT-4")

    _step(client)

    assert not any(call[0] == "create_issue" for call in host.calls)
    issue = host.issues[number]
    assert issue.title == "List posts"  # the human's title and text stay
    assert issue.body == "Readers want a list of posts."
    assert issue.labels == ["agent:todo"]
    [comment] = issue.comments
    assert comment.body.startswith("<!-- agent -->")
    assert "**TKT-4: Posts can be listed**" in comment.body
    board = client.get("/api/projects/shop/board").json()
    ticket = next(t for t in board["tickets"] if t["id"] == "TKT-4")
    assert ticket["issue"]["number"] == number


def test_an_adopted_issue_gets_its_comment_edited_not_its_body(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    _cart_done(client, settings, tmp_path)
    number = host.add_issue("List posts", "Readers want a list of posts.")
    _import_held(client, number)
    _ticket(settings)
    _plans(settings, "TKT-4")
    _step(client)
    set_status(settings, "shop", "TKT-4", "abandoned")
    write_workspace_file(settings, "shop", "work/requirements/RQ-2/scenarios/a.feature", POSTS_FEATURE + "\n")
    write_workspace_file(
        settings, "shop", "work/requirements/RQ-2/tickets/TKT-4.md", "## What changes\nA new brief.\n"
    )

    _step(client)

    issue = host.issues[number]
    assert issue.body == "Readers want a list of posts."
    assert issue.labels == ["agent:abandoned"]
    assert len(issue.comments) == 1
    assert ("edit_issue_comment", number) in host.calls
    assert "A new brief." in issue.comments[0].body
    assert not any(call[0] == "set_issue_body" for call in host.calls)


def _plans(settings: Settings, *tickets: str) -> None:
    for ticket in tickets:
        write_workspace_file(settings, "shop", f"work/plans/{ticket}.md", f"# {ticket}\n")


def _confirm(client: TestClient, settings: Settings, *tickets: str) -> None:
    """Planning starts for the tickets (their plans are written): only now does anything reach the host."""
    for ticket in tickets:
        write_workspace_file(settings, "shop", f"work/plans/{ticket}.md", f"# {ticket}\n")
    client.post("/api/projects/shop/issues/sync")


def _two_tickets(client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any) -> int:
    _cart_done(client, settings, tmp_path)
    number = host.add_issue("Posts", "Posts can be listed and deleted.")
    _import_held(client, number)
    _ticket(settings, TWO_TICKETS)
    _step(client)
    assert not any(c[0] == "create_issue" for c in host.calls)  # todo tickets open no issue yet
    _confirm(client, settings, "TKT-4", "TKT-5")
    return number


def test_several_tickets_open_their_own_issues_under_the_imported_one(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    number = _two_tickets(client, host, settings, tmp_path)

    mine = {i.title: n for n, i in host.issues.items() if n != number}
    assert sorted(mine) == ["TKT-4: Posts can be listed", "TKT-5: Posts can be deleted"]
    assert sorted(host.issues[number].children) == sorted(mine.values())
    assert host.issues[number].comments == []  # a parent gets no status comment
    _step(client)
    assert sum(1 for c in host.calls if c[0] == "add_sub_issue") == 2  # linked once


def test_the_imported_issue_closes_once_every_ticket_is_finished(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    number = _two_tickets(client, host, settings, tmp_path)
    set_status(settings, "shop", "TKT-4", "done")
    _step(client)
    assert host.issues[number].state == "open"  # TKT-5 is still to do

    set_status(settings, "shop", "TKT-5", "abandoned")
    _step(client)
    _step(client)

    parent = host.issues[number]
    assert parent.state == "closed"
    assert host.calls.count(("close_issue", number)) == 1
    [summary] = parent.comments
    assert summary.body.startswith("<!-- agent -->\nEvery ticket of this issue is finished:")
    assert "TKT-4: Posts can be listed — done" in summary.body
    assert "TKT-5: Posts can be deleted — abandoned" in summary.body


def test_an_imported_issue_whose_tickets_were_all_abandoned_stays_open(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    number = _two_tickets(client, host, settings, tmp_path)
    set_status(settings, "shop", "TKT-4", "abandoned")
    set_status(settings, "shop", "TKT-5", "abandoned")

    _step(client)

    assert host.issues[number].state == "open"
    assert not any(c[0] == "close_issue" for c in host.calls)


def test_an_adopted_issue_is_left_to_its_mr_to_close(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    _cart_done(client, settings, tmp_path)
    number = host.add_issue("List posts")
    _import_held(client, number)
    _ticket(settings)
    _plans(settings, "TKT-4")
    _step(client)
    set_status(settings, "shop", "TKT-4", "done")

    _step(client)

    assert host.issues[number].state == "open"  # merging the MR (Closes #N) closes it on the host
    assert host.issues[number].labels == ["agent:done"]


ONLY_TKT_5 = """requirement: RQ-2
tickets:
  - id: TKT-5
    title: Posts can be deleted
    scope: [api]
    scenarios: [SC-4]
    depends_on: []
"""
ONLY_TKT_6 = ONLY_TKT_5.replace("TKT-5", "TKT-6").replace("deleted", "shown")


def _adopted(client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any) -> int:
    _cart_done(client, settings, tmp_path)
    number = host.add_issue("List posts", "Readers want a list of posts.")
    _import_held(client, number)
    _ticket(settings)
    _plans(settings, "TKT-4")
    _step(client)
    return number


def _own(host: FakeHost, ticket: str) -> int:
    return next(n for n, i in host.issues.items() if i.title.startswith(f"{ticket}:"))


def test_revised_into_several_tickets_the_adopted_issue_becomes_their_parent(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    number = _adopted(client, host, settings, tmp_path)
    _ticket(settings, TWO_TICKETS)  # Revise tickets: TKT-4 stays, TKT-5 joins it

    _step(client)
    assert sum(1 for c in host.calls if c[0] == "create_issue") == 1  # TKT-5's waits for its planning
    _confirm(client, settings, "TKT-4", "TKT-5")

    parent = host.issues[number]
    assert sorted(parent.children) == sorted([_own(host, "TKT-4"), _own(host, "TKT-5")])
    assert parent.labels == []  # a parent carries no ticket status
    [note] = parent.comments  # the adoption comment now says why it let go
    assert "revised into several" in note.body
    assert host.issues[_own(host, "TKT-4")].labels == ["agent:todo"]
    _step(client)
    assert sum(1 for c in host.calls if c[0] == "create_issue") == 2  # stable on the next sync


def test_a_dropped_adopting_ticket_lets_a_new_only_ticket_adopt_the_issue(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    number = _adopted(client, host, settings, tmp_path)
    _ticket(settings, ONLY_TKT_6)  # Revise tickets replaced TKT-4 with TKT-6
    _plans(settings, "TKT-6")

    _step(client)

    issue = host.issues[number]
    assert not any(c[0] == "create_issue" for c in host.calls)
    assert issue.labels == ["agent:todo"]
    first, second = issue.comments
    assert "TKT-4 was dropped" in first.body
    assert "**TKT-6: Posts can be shown**" in second.body
    board = client.get("/api/projects/shop/board").json()
    assert next(t for t in board["tickets"] if t["id"] == "TKT-6")["issue"]["number"] == number


def test_revised_down_to_one_ticket_it_closes_its_issue_and_adopts_the_parent(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    number = _two_tickets(client, host, settings, tmp_path)
    own_5, own_4 = _own(host, "TKT-5"), _own(host, "TKT-4")
    _ticket(settings, ONLY_TKT_5)  # Revise tickets dropped TKT-4

    _step(client)

    assert host.issues[own_5].state == "closed"
    assert host.issues[own_5].comments[-1].body.endswith(f"TKT-5 continues in #{number}.")
    assert host.issues[own_4].labels == ["agent:abandoned"]
    parent = host.issues[number]
    assert parent.state == "open"
    assert parent.labels == ["agent:todo"]
    assert "**TKT-5: Posts can be deleted**" in parent.comments[-1].body
    board = client.get("/api/projects/shop/board").json()
    assert next(t for t in board["tickets"] if t["id"] == "TKT-5")["issue"]["number"] == number


def test_an_unchanged_issue_shows_no_change(client: TestClient, host: FakeHost, tmp_path: Any) -> None:
    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("List posts", "text")
    _import_held(client, number)
    host.comment_issue(None, number, "<!-- agent -->\nstatus")  # type: ignore[arg-type]  # the agent's own

    assert client.get("/api/projects/shop/requirements/RQ-2").json()["source_change"] is None
    r = client.post("/api/projects/shop/requirements/RQ-2/source")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "issue_unchanged"


def test_an_edited_issue_rewrites_a_new_requirement(
    client: TestClient, host: FakeHost, tmp_path: Any
) -> None:
    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("List posts", "Readers want posts.")
    _import_held(client, number)
    host.issues[number].body = "Readers want posts, newest first."
    host.issue_reply(number, "And paged, please.", "alice")

    change = client.get("/api/projects/shop/requirements/RQ-2").json()["source_change"]
    assert change["action"] == "update"
    assert "newest first" in change["text"] and "And paged, please." in change["text"]

    assert client.post("/api/projects/shop/requirements/RQ-2/source").status_code == 200

    detail = client.get("/api/projects/shop/requirements/RQ-2").json()
    assert "newest first" in detail["body"]
    assert detail["source_change"] is None
    assert detail["source"]["number"] == number


def test_an_edited_issue_revises_tickets_nobody_started(
    client: TestClient, llm: Any, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    from tests.functional.test_requirements import _ticket_outputs

    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("Tax on the cart", "Show tax.")
    _import_held(client, number)
    llm.script = _ticket_outputs()
    wait_run(client, client.post("/api/projects/shop/requirements/RQ-2/spec").json()["id"])
    assert client.get("/api/projects/shop/requirements/RQ-2").json()["status"] == "ticketed"
    host.issues[number].body = "Show tax, in EUR."

    assert client.get("/api/projects/shop/requirements/RQ-2").json()["source_change"]["action"] == "revise"
    llm.script = _ticket_outputs()
    r = client.post("/api/projects/shop/requirements/RQ-2/source")

    assert r.status_code == 200
    detail = client.get("/api/projects/shop/requirements/RQ-2").json()
    feedback = next(f["content"] for f in detail["files"] if f["path"] == "feedback.md")
    assert "The issue changed since it was imported" in feedback and "in EUR" in feedback
    assert detail["runs"][-1]["run"]["agent"] == "spec"


def test_an_edited_issue_of_started_work_is_only_shown(
    client: TestClient, llm: Any, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    from tests.functional.test_requirements import _ticket_outputs

    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("Tax on the cart", "Show tax.")
    _import_held(client, number)
    llm.script = _ticket_outputs()
    wait_run(client, client.post("/api/projects/shop/requirements/RQ-2/spec").json()["id"])
    set_status(settings, "shop", "TKT-4", "planned")
    host.issues[number].body = "Show tax, in EUR."

    assert client.get("/api/projects/shop/requirements/RQ-2").json()["source_change"]["action"] == "none"
    r = client.post("/api/projects/shop/requirements/RQ-2/source")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "requirement_started"


@pytest.mark.parametrize("kind", ["issues", "work_items"])
def test_a_gitlab_issue_or_work_item_url_gives_its_number(kind: str) -> None:
    """GitLab links an issue as `/-/issues/n` or, in its newer UI, `/-/work_items/n`: both are that issue."""
    git_url = "https://gitlab.example.com/GTI/platform/authorization.git"
    url = f"https://gitlab.example.com/GTI/platform/authorization/-/{kind}/271"
    assert issue_number(url, git_url) == 271


def test_an_imported_issue_becomes_one_ticket_on_the_board_with_no_create_tickets(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Any
) -> None:
    """Import starts spec, which adds what the issue lacks (REQs, scenarios) as one ticket; it reaches the
    board as todo, ready for Plan, and takes the imported issue as its own (no new issue)."""
    _cart_done(client, settings, tmp_path)
    number = host.add_issue("Show tax", "The cart shows tax.")
    llm.script = _ticket_outputs()

    client.post(IMPORT, json={"issue": str(number)})

    deadline = time.monotonic() + 5
    while client.get("/api/projects/shop/requirements/RQ-2").json()["status"] == "specifying":
        assert time.monotonic() < deadline, "spec did not finish"
        time.sleep(0.02)
    assert client.get("/api/projects/shop/requirements/RQ-2").json()["status"] == "ticketed"
    board = client.get("/api/projects/shop/board").json()["tickets"]
    [ticket] = [t for t in board if t["requirement"] == "RQ-2"]
    assert ticket["status"] == "todo"
    _step(client)
    assert host.issues[number].labels == []  # nothing on the issue before its planning starts
    _plans(settings, "TKT-4")
    _step(client)
    assert not any(c[0] == "create_issue" for c in host.calls)
    assert host.issues[number].labels == ["agent:todo"]
