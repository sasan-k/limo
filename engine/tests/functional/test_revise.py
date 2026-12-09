"""Revise tickets: feedback on a ticketed requirement runs spec again, which may rewrite its tickets, as long
as none of them was queued or started. Each ticket carries spec's plain-words brief."""

from pathlib import Path

from fastapi.testclient import TestClient
from httpx import Response

from limo.config import Settings
from tests.builders import add_cart_project, set_status, wait_run, write_workspace_file
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final
from tests.functional.test_requirements import REQS, TAX_FEATURE, _create, _spec, _ticket_outputs, _write

FOLDER = "work/requirements/RQ-2"
BRIEF = "## What changes\nThe cart shows tax.\n\n## After it is done\n- 2 apples at $3 → tax $0.60\n"
SPLIT_MAP = (
    "requirement: RQ-2\ntickets:\n"
    "  - id: TKT-5\n    title: Tax is computed\n    scope: [api]\n    scenarios: [SC-4]\n    depends_on: []\n"
    "  - id: TKT-6\n    title: Tax is shown\n    scope: [ui]\n    scenarios: [SC-5]\n"
    "    depends_on: [TKT-5]\n"
)
SPLIT_FEATURE = TAX_FEATURE + "\n  @SC-5 @REQ-4\n  Scenario: Tax line\n    Given a cart\n"


def _ticketed(client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    for ticket in ("TKT-1", "TKT-2", "TKT-3"):
        set_status(settings, "shop", ticket, "done")
    _create(client)
    llm.script = [*_ticket_outputs()[:-1], _write(f"{FOLDER}/tickets/TKT-4.md", BRIEF, "tu_4"), final()]
    _spec(client)


def _revise(client: TestClient, text: str = "Split it: engine first, then the UI.") -> Response:
    return client.post(f"{REQS}/RQ-2/revise", json={"text": text})


def test_each_ticket_shows_spec_s_plain_words_brief(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _ticketed(client, llm, settings, tmp_path)
    assert client.get("/api/projects/shop/board/TKT-4").json()["brief"] == BRIEF.strip()
    assert client.get("/api/projects/shop/board/TKT-1").json()["brief"] is None
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", "# TKT-4\n")  # its planning started
    client.post("/api/projects/shop/issues/sync")
    issue = next(i for i in host.issues.values() if i.title.startswith("TKT-4"))
    assert issue.body.startswith(BRIEF.strip())


def test_feedback_runs_spec_again_and_its_new_tickets_replace_the_first_ones(
    client: TestClient, host: FakeHost, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _ticketed(client, llm, settings, tmp_path)
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", "# TKT-4\n")  # an issue opened earlier
    client.post("/api/projects/shop/issues/sync")
    assert client.get(f"{REQS}/RQ-2").json()["revisable"] is True
    llm.script = [
        _write(f"{FOLDER}/scenarios/tax.feature", SPLIT_FEATURE, "tu_1"),
        _write(f"{FOLDER}/map.yaml", SPLIT_MAP, "tu_2"),
        _write(f"{FOLDER}/tickets/TKT-5.md", "## What changes\nTax is computed.\n", "tu_3"),
        final(),
    ]
    r = _revise(client)
    assert r.status_code == 202
    wait_run(client, r.json()["id"])
    task = llm.requests[-2].messages[0]["content"]
    assert "Split it: engine first, then the UI." in task  # feedback.md is in its prompt
    assert f'<file path="{FOLDER}/tickets/TKT-4.md">' in task
    assert client.get(f"{REQS}/RQ-2").json()["status"] == "ticketed"
    board = client.get("/api/projects/shop/board").json()["tickets"]
    assert [t["id"] for t in board if t["requirement"] == "RQ-2"] == ["TKT-5", "TKT-6"]
    workspace = settings.workspaces_dir / "shop" / FOLDER
    assert not (workspace / "tickets/TKT-4.md").exists()  # the dropped ticket's brief goes with it
    assert "id: TKT-4" in (workspace / "history/rev-1/map.yaml").read_text()  # its id is never reused
    assert "## Feedback 1" in (workspace / "feedback.md").read_text()
    client.post("/api/projects/shop/issues/sync")
    assert host.issues[1].state == "open"  # kept for TKT-5 or TKT-6, which have not started planning
    write_workspace_file(settings, "shop", "work/plans/TKT-5.md", "# TKT-5\n")
    client.post("/api/projects/shop/issues/sync")
    [issue] = host.issues.values()  # the first ticket to plan took over TKT-4's issue; TKT-6 still waits
    assert issue.title.startswith("TKT-5: ") and issue.state == "open"
    assert issue.comments[-1].body.endswith("this issue now tracks TKT-5 instead of TKT-4.")


def test_tickets_are_not_revised_once_one_is_queued_or_started(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _ticketed(client, llm, settings, tmp_path)
    assert client.put("/api/projects/shop/board/queue/TKT-4").status_code == 200
    r = _revise(client)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "requirement_not_revisable")
    assert client.get(f"{REQS}/RQ-2").json()["revisable"] is False
    client.delete("/api/projects/shop/board/queue/TKT-4")
    set_status(settings, "shop", "TKT-4", "planned")
    assert _revise(client).status_code == 409
    assert not (settings.workspaces_dir / "shop" / FOLDER / "feedback.md").exists()


def test_blank_feedback_and_a_new_requirement_are_refused(client: TestClient, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    _create(client)
    assert _revise(client, "   ").status_code == 422
    assert _revise(client).json()["error"]["code"] == "requirement_not_revisable"
