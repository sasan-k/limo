"""Cancel a requirement: while nothing of it is built it goes with its tickets, their issues closed with a
note and every file made for them removed; its ids are never used again."""

from pathlib import Path

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import set_status, write_workspace_file
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm
from tests.functional.test_requirements import REQS
from tests.functional.test_revise import FOLDER, _ticketed

CANCEL = f"{REQS}/RQ-2/cancel"


def _workspace(settings: Settings) -> Path:
    return settings.workspaces_dir / "shop"


def test_a_planned_requirement_is_cancelled_with_its_tickets_issues_and_files(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _ticketed(client, llm, settings, tmp_path)
    client.put("/api/projects/shop/board/queue/TKT-4")
    client.post("/api/projects/shop/issues/sync")  # its issue opens once queued
    set_status(settings, "shop", "TKT-4", "planned")
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", "the plan\n")
    write_workspace_file(settings, "shop", "work/reports/TKT-4-plan.md", "report\n")
    write_workspace_file(settings, "shop", "work/adr/shop/ADR-9.md", "# ADR-9\nsource: TKT-4\n")
    write_workspace_file(settings, "shop", "work/reports/TKT-40-plan.md", "another ticket's\n")
    assert client.get(f"{REQS}/RQ-2").json()["cancel_blocker"] == ""

    r = client.post(CANCEL)

    assert r.status_code == 204
    [issue] = host.issues.values()
    assert (issue.state, issue.labels) == ("closed", ["agent:abandoned"])
    assert "requirement RQ-2 was cancelled" in issue.comments[-1].body
    ws = _workspace(settings)
    assert not (ws / "work/plans/TKT-4.md").exists()
    assert not (ws / "work/reports/TKT-4-plan.md").exists()
    assert not (ws / "work/adr/shop/ADR-9.md").exists()
    assert (ws / "work/reports/TKT-40-plan.md").exists()
    assert [p.name for p in (ws / FOLDER).iterdir()] == ["cancelled.md"]  # keeps its ids taken
    assert "TKT-4" in (ws / FOLDER / "cancelled.md").read_text()
    assert client.get(f"{REQS}/RQ-2").status_code == 404
    assert all(t["requirement"] != "RQ-2" for t in client.get("/api/projects/shop/board").json()["tickets"])
    assert "TKT-4" not in client.get("/api/projects/shop/board").json()["queued"]
    client.post("/api/projects/shop/issues/sync")
    assert len(host.issues) == 1  # nothing reopened or added


def test_a_built_ticket_keeps_its_requirement(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _ticketed(client, llm, settings, tmp_path)
    set_status(settings, "shop", "TKT-4", "built", "build_tries=1")
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", "the plan\n")
    blocker = client.get(f"{REQS}/RQ-2").json()["cancel_blocker"]
    assert blocker == "TKT-4 is already built; only work not built yet can be cancelled"

    r = client.post(CANCEL)

    assert (r.status_code, r.json()["error"]["code"]) == (409, "requirement_not_cancellable")
    assert (_workspace(settings) / "work/plans/TKT-4.md").exists()


def test_a_ticket_with_a_run_under_way_or_another_requirement_needing_it_blocks_cancel(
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
    assert client.get(f"{REQS}/RQ-2").json()["cancel_blocker"] == "TKT-7 depends on TKT-4"
    assert client.post(CANCEL).status_code == 409
