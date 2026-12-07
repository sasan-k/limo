"""The engine owns the MR: its description (Problem, Solution, `Closes #N`) is rewritten on every push, the
reviewers are asked once the pipeline is green, and a failed pipeline or a conflict with the default branch
goes to a Build fix pass, which starts with that merge in progress."""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.hosts.ports import LIMO_MARK
from tests.builders import add_cart_project, get_status, set_status, ticket_dir, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

STEP = "/api/projects/shop/step"
POLL = "/api/projects/shop/poll"
NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)


def _built() -> list[object]:
    return [tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]}), final()]


def _ship(client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["proxima"]}).is_success
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        *_built(),
    ]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"


def _push_to_main(tmp_path: Path, files: dict[str, str]) -> None:
    """Another ticket merged: commit `files` on origin's main."""
    clone = tmp_path / f"other-{len(list(tmp_path.glob('other-*')))}"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "shop.git"), str(clone)], check=True)
    for rel, text in files.items():
        (clone / rel).write_text(text)
    git = ["git", "-C", str(clone), "-c", "user.name=x", "-c", "user.email=x@x"]
    subprocess.run([*git, "commit", "-qam", "other ticket"], check=True)
    subprocess.run([*git, "push", "-q", "origin", "main"], check=True)


@NO_VERIFY
def test_the_reviewers_are_asked_once_the_pipeline_is_green(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    host.mrs[1].ci = "running"
    client.post(POLL)
    assert host.mrs[1].reviewers == [] and host.mrs[1].notes == []
    host.mrs[1].ci = "success"
    client.post(POLL)
    assert host.mrs[1].reviewers == ["proxima"]
    assert host.mrs[1].notes[-1].body == f"{LIMO_MARK}\n@proxima please review and approve."
    client.post(POLL)
    assert len(host.mrs[1].notes) == 1  # asked once


@NO_VERIFY
def test_a_failed_pipeline_goes_to_a_build_fix_pass(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    host.mrs[1].ci, host.mrs[1].ci_failed = "failed", ("unit — https://ci.example/1",)
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "planned"
    assert host.mrs[1].reviewers == []  # not asked on a red pipeline
    llm.script = _built()
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=1")
    assert "The pipeline failed on" in run["note"] and "unit — https://ci.example/1" in run["note"]


@NO_VERIFY
def test_the_description_closes_the_issue_and_is_rewritten_on_every_push(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    issue = next(n for n, i in host.issues.items() if i.title.startswith("TKT-1:"))
    mr = host.mrs[1]
    assert f"\n\nCloses #{issue}\n\n## Problem\n" in mr.description
    assert "## Review" in mr.description
    mr.description = ""  # e.g. an MR opened before descriptions were written
    host.request_changes(1, "rename total()", author="ann")
    client.post(POLL)
    llm.script = _built()
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    assert f"Closes #{issue}" in mr.description


@NO_VERIFY
def test_a_conflict_with_main_goes_to_a_fix_pass_that_resolves_the_merge(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    _push_to_main(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"})
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 3\n"}),
        *_built(),
    ]
    run = client.post(STEP).json()["run"]
    assert "Merge conflicts with origin/main in: src/cart.py" in run["note"]
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    bare = str(tmp_path / "shop.git")
    merged = subprocess.run(["git", "-C", bare, "merge-base", "--is-ancestor", "main", "limo/TKT-1"])
    assert merged.returncode == 0  # the branch now holds main: the MR merges cleanly
    assert client.post(POLL).json()["changes_requested"] == []


@NO_VERIFY
def test_conflict_markers_left_by_a_fix_pass_are_not_pushed(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    _push_to_main(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"})
    client.post(POLL)
    llm.script = _built()  # finishes without resolving the conflict
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert "<<<<<<< " in (ticket_dir(settings, "shop", "TKT-1") / "src/cart.py").read_text()
    assert client.post(STEP).json()["reason"] == "shipped"
    assert get_status(settings, "shop", "TKT-1") == "planned"  # back to Build, nothing pushed
    bare = str(tmp_path / "shop.git")
    behind = subprocess.run(["git", "-C", bare, "merge-base", "--is-ancestor", "main", "limo/TKT-1"])
    assert behind.returncode != 0


@NO_VERIFY
def test_an_approved_mr_whose_worktree_is_gone_still_gets_its_conflicts_fixed(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    host.approve(1)
    worktree = ticket_dir(settings, "shop", "TKT-1")
    workspace = str(settings.workspaces_dir / "shop")
    subprocess.run(["git", "-C", workspace, "worktree", "remove", "--force", str(worktree)], check=True)
    _push_to_main(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"})
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    llm.script = _built()
    run = client.post(STEP).json()["run"]
    assert "Merge conflicts with origin/main in: src/cart.py" in run["note"]


@NO_VERIFY
def test_feedback_typed_in_limo_carries_the_conflicts_the_engine_finds(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    _push_to_main(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"})
    llm.script = _built()
    r = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "fix the conflicts with main"})
    run = r.json()["run"]
    assert run["args"] == "review=1"
    assert "fix the conflicts with main" in run["note"]
    assert "Merge conflicts with origin/main in: src/cart.py" in run["note"]
