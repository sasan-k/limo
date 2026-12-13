"""A fix pass that stops short of review must not strand the ticket: what it committed is pushed so the
pipeline runs on it; a build that ends by writing a tool call as text is not a success; only the newest
resolver note reaches Build; auto-merge is not asked for again while the pipeline is red."""

import json
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.agents.service import WRITTEN_CALL_NUDGE, written_call
from limo.config import Settings
from limo.incidents.models import IncidentRow
from limo.incidents.repo import IncidentRepo
from limo.projects.repo import ProjectRepo
from tests.builders import add_cart_project, get_status, set_auto_merge, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use
from tests.functional.test_mr_catch_up import CI, POLL, STEP, _log, _on_branch, _ship

NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)
CALL_AS_TEXT = '<invoke name="run_command"><parameter name="argv">["fx","set"]</parameter></invoke>'


def _commit_in_worktree(settings: Settings, rel: str) -> None:
    tree = settings.tickets_dir / "shop" / "TKT-1"
    (tree / rel).write_text("x\n")
    git = ["git", "-C", str(tree), "-c", "user.name=x", "-c", "user.email=x@x"]
    subprocess.run([*git, "add", rel], check=True)
    subprocess.run([*git, "commit", "-qm", "fix pass work"], check=True)


@NO_VERIFY
def test_commits_a_stopped_fix_pass_left_are_pushed_so_the_pipeline_runs_on_them(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path, CI)
    host.mrs[1].ci = "failed"
    client.post(POLL)
    assert get_status(settings, "shop", "TKT-1") == "planned"  # a fix pass is due
    _commit_in_worktree(settings, "merged.txt")  # it merged main, then stopped without moving the ticket

    client.post(POLL)

    assert _on_branch(tmp_path, "merged.txt")
    assert "Pushed the commits a fix pass left unpushed, so the pipeline runs on them" in _log(client)
    assert not any("please review" in n.body for n in host.mrs[1].notes)  # asking waits for review


@NO_VERIFY
def test_auto_merge_is_not_asked_for_again_while_the_pipeline_is_red(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path, extra=CI)
    set_auto_merge(client)
    host.fail_next.add("enable_auto_merge")
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]}), final()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    client.post(STEP)  # ships; the host refuses auto-merge
    host.mrs[1].ci = "failed"
    client.post(POLL)
    client.post(POLL)
    assert ("enable_auto_merge", 1) not in host.calls
    host.mrs[1].ci = "success"
    client.post(POLL)
    assert ("enable_auto_merge", 1) in host.calls


def test_a_tool_call_written_as_text_is_recognised() -> None:
    assert written_call(CALL_AS_TEXT)
    assert written_call('{"type": "tool_use", "name": "x"}')
    assert not written_call("Done: the cart shows a total.")
    assert not written_call(None)


def test_a_build_that_writes_its_tool_call_as_text_is_told_so_and_then_does_not_count_as_done(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [final(CALL_AS_TEXT)] * 3
    run = wait_run(client, client.post(STEP).json()["run"]["id"])
    assert run["status"] == "failed"
    assert "writing a tool call as text" in run["error"]
    nudged = [r for r in llm.requests if any(m.get("content") == WRITTEN_CALL_NUDGE for m in r.messages)]
    assert nudged  # it was told, before the run gave up


def test_only_the_newest_resolver_note_reaches_build_and_older_ones_never_do(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    repo = IncidentRepo(settings.db_path)
    for k, note in ((1, "OLD NOTE"), (2, "NEW NOTE")):
        action = json.dumps({"type": "retry", "stage": "build", "note": note})
        repo.add(
            project.id, IncidentRow(f"i{k}", "TKT-1", k, "no-transition", "resolved", None, None, action)
        )
        repo.set_note_pending(f"i{k}", True)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [final()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    task = json.dumps(llm.requests[0].messages[0]["content"])
    assert "NEW NOTE" in task and "OLD NOTE" not in task
    assert repo.pending_note(project.id, "TKT-1") is None
