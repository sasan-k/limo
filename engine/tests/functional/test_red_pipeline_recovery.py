"""A red pipeline that is not the change's fault (a job that timed out or flaked) must not keep a ticket in
Build: a fix pass that finds nothing to change gets the failed jobs run once more, and a green MR whose
ticket waits in Build for a fix goes back to review (reviewers asked, auto-merge on) without a person."""

import subprocess
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.hosts.ports import ReviewComment
from limo.hosts.repo import MergeRequestRepo
from limo.incidents.audit import describe
from limo.incidents.models import IncidentRow
from limo.incidents.repo import IncidentRepo
from limo.projects.repo import ProjectRepo
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

STEP = "/api/projects/shop/step"
POLL = "/api/projects/shop/poll"
NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)


def _red(client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path) -> None:
    """TKT-1's MR is open and its pipeline failed: the ticket is back in Build for a fix pass."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]}),
        final(),
    ]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    host.mrs[1].ci, host.mrs[1].ci_failed = "failed", ("acceptance — test timed out after 20m0s",)
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "planned"


def _noop_fix_pass(client: TestClient, llm: FakeLlm) -> None:
    """The fix pass finds nothing to change and ends without moving the ticket."""
    llm.script = [final("Nothing to fix: the job timed out.")]
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=1")
    wait_run(client, run["id"])


def _no_run_of_tkt1(client: TestClient) -> bool:
    """A step starts nothing for TKT-1 (the other tickets of the project may plan)."""
    run = client.post(STEP).json()["run"]
    return run is None or run["ticket"] != "TKT-1"


def _incidents(client: TestClient) -> list[dict[str, object]]:
    return client.get("/api/projects/shop/incidents").json()


@NO_VERIFY
def test_a_fix_pass_with_nothing_to_change_runs_the_failed_jobs_again_and_a_green_retry_goes_to_review(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _red(client, llm, settings, host, tmp_path)
    _noop_fix_pass(client, llm)
    assert client.post(POLL).json()["retried"] == ["TKT-1"]
    assert [c for c in host.calls if c[0] == "retry_pipeline"] == [("retry_pipeline", 1)]
    assert _no_run_of_tkt1(client)  # no incident, no other build while the jobs run again
    assert _incidents(client) == []
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert _no_run_of_tkt1(client)  # nothing to build or ship: it waits on its reviewers
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    log = [line.text for line in MergeRequestRepo(settings.db_path).log_for_ticket(project.id, "TKT-1")]
    assert any("ran the failed jobs again" in t for t in log)
    assert any("nothing left to fix: back to review" in t for t in log)


@NO_VERIFY
def test_a_retry_that_fails_again_goes_to_the_resolver_and_is_not_retried_twice(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _red(client, llm, settings, host, tmp_path)
    _noop_fix_pass(client, llm)
    client.post(POLL)
    host.mrs[1].ci = "failed"
    assert client.post(POLL).json()["retried"] == []
    assert client.post(POLL).json()["retried"] == []
    assert len([c for c in host.calls if c[0] == "retry_pipeline"]) == 1
    llm.script = [final()]
    run = client.post(STEP).json()["run"]
    assert run["agent"] == "resolver"  # the incident for the fix pass that left it in Build


@NO_VERIFY
def test_a_green_mr_whose_ticket_waits_for_a_fix_goes_back_to_review_without_a_fix_pass(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """Someone ran the pipeline again and it passed: the fix pass is not needed."""
    _red(client, llm, settings, host, tmp_path)
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert _no_run_of_tkt1(client)


@NO_VERIFY
def test_a_fix_pass_that_stopped_with_uncommitted_edits_keeps_the_ticket_in_build_however_green(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """Its edits (a Sonar fix) are not on the MR yet: going back to review would strand them unpushed."""
    _red(client, llm, settings, host, tmp_path)
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 2\n"}),
        final("Stopped: the build fails."),
    ]
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=1")
    wait_run(client, run["id"])
    git = client.get(f"/api/runs/{run['id']}").json()["git"]
    assert git == {"uncommitted": 1, "files": ["src/cart.py"], "commits": 0, "unpushed": 0}
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == []
    assert get_status(settings, "shop", "TKT-1") == "planned"


@NO_VERIFY
def test_uncommitted_edits_of_a_ticket_already_in_review_go_back_to_build_to_be_finished_and_pushed(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """TKT-274: a stopped fix pass's edits sat in the worktree while the ticket waited in review."""
    _red(client, llm, settings, host, tmp_path)
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == ["TKT-1"]
    (settings.tickets_dir / "shop" / "TKT-1" / "src" / "cart.py").write_text(
        "def total() -> int:\n    return 3\n"
    )
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "planned"
    llm.script = [tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]}), final()]
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=2")
    assert "uncommitted edits in src/cart.py" in run["note"]
    wait_run(client, run["id"])
    client.post(STEP)
    assert get_status(settings, "shop", "TKT-1") == "review"
    bare = tmp_path / "shop.git"
    pushed = subprocess.run(
        ["git", "-C", str(bare), "show", "limo/TKT-1:src/cart.py"], capture_output=True, text=True, check=True
    )
    assert "return 3" in pushed.stdout


@NO_VERIFY
def test_a_reviewer_comment_waiting_for_its_fix_keeps_the_ticket_in_build_however_green(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _red(client, llm, settings, host, tmp_path)
    host.mrs[1].comments.append(ReviewComment("c1", "Rename total to grand_total", "proxima"))
    assert client.post(POLL).json()["commented"] == ["TKT-1"]
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == []
    assert get_status(settings, "shop", "TKT-1") == "planned"


def test_an_incident_two_engines_open_at_once_is_added_once(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    repo = IncidentRepo(settings.db_path)

    def row() -> IncidentRow:
        return IncidentRow(uuid.uuid4().hex, "TKT-1", 1, "no-transition", "open", "run-1", None, None)

    assert repo.add(project.id, row()) is True
    assert repo.add(project.id, row()) is False
    assert len([r for r in repo.list(project.id) if r.ticket == "TKT-1"]) == 1


def test_the_resolver_audit_names_a_fix_pass() -> None:
    assert describe({"type": "fix", "note": "Raise the timeout"}) == "fix pass on the MR: Raise the timeout"


@NO_VERIFY
def test_a_resolver_decision_holds_the_ticket_in_build_however_green(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """TKT-274: the resolver sent it to Build and two minutes later a green check put it back in review."""
    _red(client, llm, settings, host, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    repo = IncidentRepo(settings.db_path)
    row = IncidentRow(uuid.uuid4().hex, "TKT-1", 1, "no-transition", "open", "run-1", None, None)
    repo.add(project.id, row)
    repo.close(row.id, "resolved", '{"type": "retry", "stage": "build"}')
    repo.set_note_pending(row.id, True)  # what a retry of build leaves until the build starts
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == []
    assert get_status(settings, "shop", "TKT-1") == "planned"
    llm.script = [final("Nothing to change.")]
    run = client.post(STEP).json()["run"]
    assert run["agent"] == "build"  # the decision is carried out: its build runs
    wait_run(client, run["id"])
    assert repo.pending_note(project.id, "TKT-1") is None


@NO_VERIFY
def test_the_resolver_looks_with_git_fx_the_database_and_the_mr_but_changes_nothing_itself(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _red(client, llm, settings, host, tmp_path)
    _noop_fix_pass(client, llm)
    client.post(POLL)
    host.mrs[1].ci = "failed"
    client.post(POLL)
    looks = [
        ("run_command", {"argv": ["git", "status", "--short"]}),
        ("run_command", {"argv": ["fx", "status", "work", "TKT-1"]}),
        ("db_query", {"sql": "SELECT agent, status FROM runs"}),
        ("host_query", {"query": "mr"}),
        ("host_query", {"query": "comments"}),
        ("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=review"]}),
        ("run_command", {"argv": ["git", "commit", "-am", "x"]}),
    ]
    llm.script = [tool_use(name, args, f"tu_{i}") for i, (name, args) in enumerate(looks)] + [final()]
    run = client.post(STEP).json()["run"]
    assert run["agent"] == "resolver"
    wait_run(client, run["id"])
    calls = client.get(f"/api/runs/{run['id']}/tool-calls").json()
    assert [c["status"] for c in calls] == ["ok", "ok", "ok", "ok", "ok", "rejected", "rejected"]
    sent = str(llm.requests[-1].messages)
    assert "MR !1" in sent and "- worktree: 0 uncommitted file(s)" in sent
    assert get_status(settings, "shop", "TKT-1") == "planned"


@NO_VERIFY
def test_a_build_sent_with_no_fix_marked_due_still_pushes_what_it_finished(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """A resolver retry of Build on a ticket whose MR had nothing due: its finished work goes out anyway."""
    _red(client, llm, settings, host, tmp_path)
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == ["TKT-1"]
    set_status(settings, "shop", "TKT-1", "planned")  # sent back to Build, no review report, no push due
    # the build it ran edited the code and finished
    (settings.tickets_dir / "shop" / "TKT-1" / "src" / "cart.py").write_text(
        "def total() -> int:\n    return 7\n"
    )
    set_status(settings, "shop", "TKT-1", "built")
    assert client.post(STEP).json()["reason"] == "shipped"
    pushed = subprocess.run(
        ["git", "-C", str(tmp_path / "shop.git"), "show", "limo/TKT-1:src/cart.py"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "return 7" in pushed.stdout


@NO_VERIFY
def test_a_retry_that_ended_red_while_a_reviewer_asked_for_changes_never_holds_the_ticket_from_build(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """TKT-274: the failed jobs ran again on a head that never moved, a reviewer's comment came in, and the
    retry's mark outlived its pipeline: the ticket sat in Build with no fix pass for 9 h."""
    _red(client, llm, settings, host, tmp_path)
    _noop_fix_pass(client, llm)
    assert client.post(POLL).json()["retried"] == ["TKT-1"]
    host.mrs[1].ci = "failed"
    host.mrs[1].comments.append(ReviewComment("c1", "fix these sonar issues", "proxima"))
    assert client.post(POLL).json()["commented"] == ["TKT-1"]
    llm.script = [  # the fix pass makes the Sonar fix, then stops before committing it
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 2\n"}),
        final("Stopped: the build fails."),
    ]
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=2")
    wait_run(client, run["id"])
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    mrs = MergeRequestRepo(settings.db_path)
    mr = mrs.open_for(project.id)[0]
    mrs.set_retried(mr.id, mr.checked_sha)  # the resolver ran the failed jobs again; they failed again
    assert client.post(POLL).json()["retried"] == []  # the retry is over: red again
    assert mrs.open_for(project.id)[0].retried_sha == f"failed:{mr.checked_sha}"
    assert get_status(settings, "shop", "TKT-1") == "planned"
    llm.script = [final()]
    tkt1 = []
    for _ in range(3):
        run = client.post(STEP).json()["run"]
        if run is None:
            break
        tkt1 += [run["agent"]] if run["ticket"] == "TKT-1" else []
        wait_run(client, run["id"])
    assert tkt1  # a fix pass, or the resolver on its incident, takes it up: never held with no run


@NO_VERIFY
def test_a_reviewer_comment_with_no_known_author_still_keeps_the_ticket_in_build_however_green(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """TKT-274: a person's MR comment recorded with no author read as the engine's own finding, and a
    green check sent the ticket back to review with the change request dropped."""
    _red(client, llm, settings, host, tmp_path)
    host.mrs[1].comments.append(ReviewComment("c1", "fix these sonar issues", ""))
    assert client.post(POLL).json()["commented"] == ["TKT-1"]
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == []
    assert get_status(settings, "shop", "TKT-1") == "planned"
