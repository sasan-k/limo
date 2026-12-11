"""Archive a requirement: it and its tickets leave the board, the runner, MR checks and the inbox with nothing
deleted; optionally its open issues and MRs are closed with a comment. Restore brings it all back."""

from pathlib import Path

from fastapi.testclient import TestClient

from limo.config import Settings
from limo.hosts.ports import HostProject, MrChanges
from limo.hosts.repo import MergeRequestRepo, NewMr
from limo.projects.repo import ProjectRepo
from tests.builders import get_status, set_status, write_workspace_file
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm
from tests.functional.test_requirements import REQS
from tests.functional.test_revise import FOLDER, _ticketed

BOARD = "/api/projects/shop/board"


def _board_ids(client: TestClient) -> set[str]:
    return {t["id"] for t in client.get(BOARD).json()["tickets"]}


def _open_mr(settings: Settings, host: FakeHost, ticket: str) -> int:
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    hp = HostProject(name="shop", git_url=project.git_url, kind=project.host)
    ref = host.open_merge_request(hp, f"limo/{ticket}", "main", ticket)
    MergeRequestRepo(settings.db_path).add(NewMr(project.id, ticket, f"limo/{ticket}"), ref)
    return ref.number


def test_an_archived_requirement_leaves_every_view_keeps_its_files_and_comes_back_on_restore(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _ticketed(client, llm, settings, tmp_path)
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", "the plan\n")
    assert client.put(f"{BOARD}/queue/TKT-4").status_code == 200
    set_status(settings, "shop", "TKT-4", "planned")
    assert client.get(f"{REQS}/RQ-2").json()["archive_blocker"] == ""

    r = client.post(f"{REQS}/RQ-2/archive", json={})

    assert r.status_code == 200
    assert r.json() == {"issues": [], "mrs": [], "errors": []}
    assert "RQ-2" not in [q["id"] for q in client.get(REQS).json()]
    [archived] = client.get(REQS, params={"archived": "true"}).json()
    assert archived["id"] == "RQ-2" and archived["archived_at"]
    assert "TKT-4" not in _board_ids(client)
    detail = client.get(f"{REQS}/RQ-2").json()
    assert [(t["id"], t["status"]) for t in detail["tickets"]] == [("TKT-4", "planned")]
    assert client.get(f"{BOARD}/TKT-4").json()["plan"] == "the plan\n"  # still there to review
    ws = settings.workspaces_dir / "shop"
    assert (ws / "work/plans/TKT-4.md").is_file() and (ws / FOLDER / "map.yaml").is_file()
    refused = client.post(f"{REQS}/RQ-2/revise", json={"text": "more"})
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "requirement_archived")
    client.post("/api/projects/shop/issues/sync")
    assert host.issues == {}  # nothing goes on the host for an archived ticket

    r = client.post(f"{REQS}/RQ-2/restore")

    assert r.status_code == 200
    assert "TKT-4" in _board_ids(client)
    assert get_status(settings, "shop", "TKT-4") == "planned"
    assert client.get(f"{REQS}/RQ-2").json()["archived_at"] is None
    assert "TKT-4" not in client.get(BOARD).json()["queued"]  # queued again by hand
    assert client.post(f"{REQS}/RQ-2/restore").status_code == 409


def test_archive_can_close_open_issues_and_mrs_and_restore_reopens_them(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _ticketed(client, llm, settings, tmp_path)
    set_status(settings, "shop", "TKT-4", "review")
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", "the plan\n")
    client.post("/api/projects/shop/issues/sync")
    [issue_number] = host.issues
    mr_number = _open_mr(settings, host, "TKT-4")

    r = client.post(f"{REQS}/RQ-2/archive", json={"close_on_host": True})

    assert r.json() == {"issues": [issue_number], "mrs": [mr_number], "errors": []}
    issue, mr = host.issues[issue_number], host.mrs[mr_number]
    assert (issue.state, mr.state) == ("closed", "closed")
    assert "RQ-2 was archived" in issue.comments[-1].body
    assert "RQ-2 was archived" in mr.notes[-1].body
    host.calls.clear()
    client.post("/api/projects/shop/poll")
    assert ("merge_request_status", mr_number) not in host.calls  # its MR is not checked while archived

    r = client.post(f"{REQS}/RQ-2/restore")

    assert r.json() == {"issues": [issue_number], "mrs": [mr_number], "errors": []}
    assert (issue.state, mr.state) == ("open", "open")
    assert "RQ-2 was restored" in issue.comments[-1].body


def test_another_requirement_needing_its_tickets_blocks_archive(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _ticketed(client, llm, settings, tmp_path)
    write_workspace_file(
        settings,
        "shop",
        "work/requirements/RQ-3/map.yaml",
        "requirement: RQ-3\ntickets:\n  - id: TKT-7\n    title: Tax report\n    scope: [api]\n"
        "    scenarios: [SC-4]\n    depends_on: [TKT-4]\n",
    )
    assert client.get(f"{REQS}/RQ-2").json()["archive_blocker"] == "TKT-7 depends on TKT-4"
    r = client.post(f"{REQS}/RQ-2/archive", json={})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "requirement_not_archivable")


def test_a_done_requirement_others_depend_on_is_archived_and_their_tickets_stay_ready(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _ticketed(client, llm, settings, tmp_path)
    set_status(settings, "shop", "TKT-4", "done")
    write_workspace_file(
        settings,
        "shop",
        "work/requirements/RQ-3/map.yaml",
        "requirement: RQ-3\ntickets:\n  - id: TKT-7\n    title: Tax report\n    scope: [api]\n"
        "    scenarios: [SC-4]\n    depends_on: [TKT-4]\n",
    )
    assert client.get(f"{REQS}/RQ-2").json()["archive_blocker"] == ""

    assert client.post(f"{REQS}/RQ-2/archive", json={}).status_code == 200

    tickets = {t["id"]: t for t in client.get(BOARD).json()["tickets"]}
    assert "TKT-4" not in tickets
    assert tickets["TKT-7"]["depends_on"] == []  # its done dependency is met, not missing
    assert client.get(f"{BOARD}/TKT-7").json()["waiting_on"] == []


def test_while_its_issues_and_mrs_are_closed_it_is_archived_and_the_requirements_answer(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """Closing on the host is two calls per issue and MR: it runs after the requirement is archived and holds
    nothing the other requirement pages wait on."""
    _ticketed(client, llm, settings, tmp_path)
    _open_mr(settings, host, "TKT-4")
    seen: list[tuple[str | None, int]] = []
    close = host.update_merge_request

    def slow_close(project: HostProject, number: int, changes: MrChanges) -> None:
        seen.append((client.get(f"{REQS}/RQ-2").json()["archived_at"], client.get(REQS).status_code))
        close(project, number, changes)

    host.update_merge_request = slow_close  # type: ignore[method-assign]

    assert client.post(f"{REQS}/RQ-2/archive", json={"close_on_host": True}).json()["mrs"] == [1]

    [(archived_at, listed)] = seen
    assert archived_at and listed == 200
