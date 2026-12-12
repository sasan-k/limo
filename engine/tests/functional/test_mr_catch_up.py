"""An MR whose branch fell behind the default branch (another ticket merged, cleanly) is caught up by Limo
with no agent: right before the reviewers are asked, and when it is approved and green but behind (a host
that fast-forwards only cannot merge it). Not on every move of the default branch: hosts reset approvals on
push."""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

STEP = "/api/projects/shop/step"
POLL = "/api/projects/shop/poll"
NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)
CI = {".gitlab-ci.yml": "test:\n  script: [pytest]\n"}


def _ship(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path, extra: dict[str, str]
) -> None:
    add_cart_project(client, tmp_path, extra=extra)
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["rev"]}).is_success
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]}),
        final(),
    ]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"


def _push_to_main(tmp_path: Path, rel: str, text: str) -> None:
    """Another ticket merged: a new file on origin's main (no conflict with TKT-1)."""
    clone = tmp_path / f"other-{len(list(tmp_path.glob('other-*')))}"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "shop.git"), str(clone)], check=True)
    (clone / rel).write_text(text)
    git = ["git", "-C", str(clone), "-c", "user.name=x", "-c", "user.email=x@x"]
    subprocess.run([*git, "add", rel], check=True)
    subprocess.run([*git, "commit", "-qm", "other ticket"], check=True)
    subprocess.run([*git, "push", "-q", "origin", "main"], check=True)


def _on_branch(tmp_path: Path, rel: str) -> bool:
    shown = subprocess.run(["git", "cat-file", "-e", f"limo/TKT-1:{rel}"], cwd=tmp_path / "shop.git")
    return shown.returncode == 0


def _log(client: TestClient) -> list[str]:
    return [e["text"] for e in client.get("/api/projects/shop/board/TKT-1").json()["merge_log"]]


@NO_VERIFY
def test_an_approved_green_mr_behind_main_is_caught_up_and_asked_to_approve_again(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path, {})
    _push_to_main(tmp_path, "src/other.py", "x = 1\n")
    client.post(POLL)  # not approved yet: no catch-up (it would only reset approvals later)
    assert not _on_branch(tmp_path, "src/other.py")
    host.approve(1)
    client.post(POLL)
    assert _on_branch(tmp_path, "src/other.py")  # main merged in and pushed, no agent run
    assert any("approved but behind" in t for t in _log(client))
    host.mrs[1].approved = False  # the host reset the approval on push
    client.post(POLL)
    assert any("please approve again" in n.body for n in host.mrs[1].notes)


@NO_VERIFY
def test_the_branch_catches_up_before_the_reviewers_are_asked(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path, CI)  # with CI the ask waits for a green pipeline
    _push_to_main(tmp_path, "src/other.py", "x = 1\n")
    host.mrs[1].ci = "success"
    client.post(POLL)
    assert _on_branch(tmp_path, "src/other.py")
    assert not any("please review" in n.body for n in host.mrs[1].notes)  # its pipeline runs again first
    assert any("before asking the reviewers" in t for t in _log(client))
    client.post(POLL)  # the new head's pipeline passed
    assert len([n for n in host.mrs[1].notes if "please review" in n.body]) == 1
