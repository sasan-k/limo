from typing import Any

from fastapi.testclient import TestClient
from httpx import Response

from limo.config import Settings
from tests.builders import add_cart_project, set_status, wait_run, write_workspace_file
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm

POSTS_MAP = """requirement: RQ-2
tickets:
  - id: TKT-4
    title: Posts can be listed
    scope: [api]
    scenarios: [SC-4]
    depends_on: []
"""
POSTS_FEATURE = """Feature: Posts

  @SC-4 @REQ-4
  Scenario: Reader lists posts
    Given a post
    When a reader lists posts
    Then the post is listed
"""
CART_TITLES = ["TKT-1: Cart shows a total", "TKT-2: Cart total includes tax", "TKT-3: Cart can be emptied"]

BRIEF_2 = "work/requirements/RQ-1/tickets/TKT-2.md"


def _post_step(client: TestClient, project: str = "shop") -> Response:
    return client.post(f"/api/projects/{project}/step")


def _run_step(client: TestClient, project: str = "shop") -> dict[str, Any]:
    """POST step, expect 200, and wait for the started run (if any) to finish."""
    r = _post_step(client, project)
    assert r.status_code == 200
    body = r.json()
    if body["run"] is not None:
        wait_run(client, body["run"]["id"])
    return body


def _planning_started(settings: Settings) -> None:
    """TKT-1 and TKT-3 have plans; TKT-2 is planned too, so every cart ticket's planning has started."""
    set_status(settings, "shop", "TKT-2", "planned")


def _issue_by_title(host: FakeHost, title: str) -> tuple[int, Any]:
    for number, issue in host.issues.items():
        if issue.title == title:
            return number, issue
    raise AssertionError(f"no issue titled {title}")


def test_ft_8_1_first_sync_creates_issue_per_ticket(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """FT-8.1 the first step creates one issue per ticket with its status label, across requirements."""
    add_cart_project(client, tmp_path)
    for ticket in ("TKT-1", "TKT-2", "TKT-3"):
        set_status(settings, "shop", ticket, "done")
    write_workspace_file(settings, "shop", "work/requirements/RQ-2/map.yaml", POSTS_MAP)
    write_workspace_file(settings, "shop", "work/requirements/RQ-2/scenarios/a.feature", POSTS_FEATURE)
    client.put("/api/projects/shop/board/queue/TKT-4")
    client.post("/api/projects/shop/issues/sync")
    assert host.issues == {}  # queued is not enough: its issue opens once its planning starts
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", "# TKT-4\n")
    client.post("/api/projects/shop/issues/sync")
    assert [i.title for i in host.issues.values()] == ["TKT-4: Posts can be listed"]
    assert host.issues[1].labels == ["agent:todo"]


def test_ft_8_2_status_change_moves_label(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """FT-8.2 a changed ticket status replaces the issue's limo label."""
    add_cart_project(client, tmp_path)
    _run_step(client)
    set_status(settings, "shop", "TKT-1", "planned")
    _run_step(client)
    set_status(settings, "shop", "TKT-1", "built")
    _run_step(client)
    _, issue = _issue_by_title(host, "TKT-1: Cart shows a total")
    assert "agent:built" in issue.labels
    assert "agent:planned" not in issue.labels


def test_ft_8_3_repeated_sync_creates_no_duplicates(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """FT-8.3 a second step does not create issues again."""
    add_cart_project(client, tmp_path)
    _planning_started(settings)
    _run_step(client)
    _run_step(client)
    assert len(host.issues) == 3
    assert sum(1 for c in host.calls if c[0] == "create_issue") == 3


def test_ft_8_4_issues_in_map_order(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """FT-8.4 issues are created in map order with the ticket id in the title."""
    add_cart_project(client, tmp_path)
    _planning_started(settings)
    _run_step(client)
    assert [host.issues[n].title for n in sorted(host.issues)] == CART_TITLES


def test_ft_8_5_create_failure_is_502_then_retried(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """FT-8.5 a host failure during create returns 502 host_error and the next step retries."""
    add_cart_project(client, tmp_path)
    _planning_started(settings)
    host.fail_next.add("create_issue")
    r = _post_step(client)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "host_error"
    assert host.issues == {}
    _run_step(client)
    assert len(host.issues) == 3


def test_ft_8_6_unchanged_status_makes_no_host_call(
    client: TestClient, host: FakeHost, tmp_path: Any
) -> None:
    """FT-8.6 a ticket whose status did not change gets no set_issue_status call."""
    add_cart_project(client, tmp_path)
    _run_step(client)
    number, _ = _issue_by_title(host, "TKT-1: Cart shows a total")
    _run_step(client)
    assert host.calls.count(("set_issue_status", number)) == 1


def test_ft_8_7_label_failure_is_502_then_retried(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """FT-8.7 a host failure during a label change returns 502 host_error and the next step retries."""
    add_cart_project(client, tmp_path)
    _run_step(client)
    set_status(settings, "shop", "TKT-1", "planned")
    host.fail_next.add("set_issue_status")
    r = _post_step(client)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "host_error"
    _run_step(client)
    _, issue = _issue_by_title(host, "TKT-1: Cart shows a total")
    assert "agent:planned" in issue.labels


def test_issue_sync_skips_tickets_finished_before_first_sync(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """Tickets already done or abandoned when first seen get no issue; open tickets still do."""
    add_cart_project(client, tmp_path)
    _planning_started(settings)
    set_status(settings, "shop", "TKT-1", "done")
    set_status(settings, "shop", "TKT-3", "abandoned")
    _run_step(client)
    assert [i.title for i in host.issues.values()] == ["TKT-2: Cart total includes tax"]
    _run_step(client)
    assert len(host.issues) == 1


def test_the_board_shows_each_tickets_issue(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """Each ticket on the board carries its issue (number and link) once Limo created it."""
    add_cart_project(client, tmp_path)
    _planning_started(settings)
    tickets = client.get("/api/projects/shop/board").json()["tickets"]
    assert all(t["issue"] is None for t in tickets)
    _post_step(client)
    tickets = {t["id"]: t for t in client.get("/api/projects/shop/board").json()["tickets"]}
    number, issue = _issue_by_title(host, "TKT-1: Cart shows a total")
    assert tickets["TKT-1"]["issue"]["number"] == number
    assert tickets["TKT-1"]["issue"]["url"].endswith(f"/{number}")


def test_issue_body_carries_the_tickets_spec(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """The issue description holds the requirement, scope, dependency link, REQs and scenarios, no plan."""
    add_cart_project(client, tmp_path)
    _planning_started(settings)
    _run_step(client)
    one, first = _issue_by_title(host, "TKT-1: Cart shows a total")
    _, second = _issue_by_title(host, "TKT-2: Cart total includes tax")
    assert "**Requirement:** RQ-1 — Cart" in first.body
    assert "**Scope:** api" in first.body
    assert "- **REQ-1** [F] total" in first.body
    assert "Scenario: Cart shows a total" in first.body
    assert "## Plan" not in first.body and "cart logic" not in first.body  # its plan stays in Limo
    assert f"**Depends on:** TKT-1 (#{one})" in second.body
    assert "**REQ-1**" not in second.body
    assert "## Plan" not in second.body


def test_issue_body_is_rewritten_only_when_the_spec_changes(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """A new brief rewrites the issue description once; an unchanged spec makes no host call."""
    add_cart_project(client, tmp_path)
    _planning_started(settings)
    _run_step(client)
    number, _ = _issue_by_title(host, "TKT-2: Cart total includes tax")
    _run_step(client)
    assert ("set_issue_body", number) not in host.calls
    write_workspace_file(settings, "shop", BRIEF_2, "## What changes\nadd tax\n")
    _run_step(client)
    _run_step(client)
    assert host.calls.count(("set_issue_body", number)) == 1
    assert "add tax" in host.issues[number].body


def test_ticket_details_show_the_spec(client: TestClient, settings: Settings, tmp_path: Any) -> None:
    """Ticket details carry the spec: requirement, REQs, NFRs and the answered questions that touch it."""
    add_cart_project(client, tmp_path)
    write_workspace_file(
        settings,
        "shop",
        "work/requirements/RQ-1/nfr.md",
        "| ID | From | Category | Statement | Target | ADR |\n|---|---|---|---|---|---|\n"
        "| NFR-1 | REQ-2 | performance | Tax is quick | p95 < 50ms | pending |\n",
    )
    write_workspace_file(
        settings,
        "shop",
        "work/requirements/RQ-1/questions.md",
        "## Q-1 [answered] Which tax rate?\n- from: REQ-2\n- blocks: SC-2\n- answer: 20%\n\n"
        "## Q-2 [answered] Empty on logout?\n- from: REQ-3\n- blocks: SC-3\n- answer: yes\n",
    )
    spec = client.get("/api/projects/shop/board/TKT-2").json()["spec"]
    assert "- **REQ-2** [F] tax" in spec
    assert "- **NFR-1** (performance) Tax is quick — target: p95 < 50ms" in spec
    assert "- **Q-1** Which tax rate? → 20%" in spec
    assert "**Q-2**" not in spec


def test_sync_issues_rewrites_issues_without_starting_a_run(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Any
) -> None:
    """Sync issues creates the issues, then rewrites only a changed description, and starts no run."""
    add_cart_project(client, tmp_path)
    _planning_started(settings)
    r = client.post("/api/projects/shop/issues/sync")
    assert r.status_code == 200
    assert r.json() == {"created": 3, "updated": 0}
    assert llm.requests == []
    number, _ = _issue_by_title(host, "TKT-2: Cart total includes tax")
    write_workspace_file(settings, "shop", BRIEF_2, "## What changes\nadd tax\n")
    assert client.post("/api/projects/shop/issues/sync").json() == {"created": 0, "updated": 1}
    assert "add tax" in host.issues[number].body
    assert client.post("/api/projects/shop/issues/sync").json() == {"created": 0, "updated": 0}
    assert llm.requests == []


def test_sync_issues_unknown_project(client: TestClient) -> None:
    assert client.post("/api/projects/nope/issues/sync").status_code == 404


ONE_CART_TICKET = """requirement: RQ-1
tickets:
  - id: TKT-9
    title: Cart shows a total with tax and can be emptied
    scope: [api]
    scenarios: [SC-1, SC-2, SC-3]
    depends_on: []
"""


def test_revised_tickets_take_over_the_dropped_ones_issues_and_close_the_rest(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Any
) -> None:
    """Tickets revised from three into one: the new ticket reuses the first dropped issue (retitled and
    rewritten, no new issue); the two left over are closed with a comment saying why."""
    add_cart_project(client, tmp_path)
    _planning_started(settings)
    client.post("/api/projects/shop/issues/sync")
    assert len(host.issues) == 3
    write_workspace_file(settings, "shop", "work/requirements/RQ-1/map.yaml", ONE_CART_TICKET)
    write_workspace_file(settings, "shop", "work/plans/TKT-9.md", "# TKT-9\n")  # its planning started

    client.post("/api/projects/shop/issues/sync")

    assert len(host.issues) == 3  # none opened
    kept = host.issues[1]
    assert (kept.title, kept.state) == ("TKT-9: Cart shows a total with tax and can be emptied", "open")
    assert kept.labels == ["agent:todo"]
    assert kept.comments[-1].body.endswith("this issue now tracks TKT-9 instead of TKT-1.")
    for number, ticket in ((2, "TKT-2"), (3, "TKT-3")):
        issue = host.issues[number]
        assert (issue.state, issue.labels) == ("closed", ["agent:abandoned"])
        assert issue.comments[-1].body.endswith(f"{ticket} was dropped when the tickets were revised.")
    board = client.get("/api/projects/shop/board").json()["tickets"]
    assert next(t for t in board if t["id"] == "TKT-9")["issue"]["number"] == 1
