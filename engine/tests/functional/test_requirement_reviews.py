"""A requirement document's files go to review on limo/RQ-n (never straight to the default branch), pushed at
each step that writes them; its tickets are planned only once that branch's MR is merged."""

import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.llm.ports import LlmResponse
from tests.builders import add_cart_project, wait_run, write_workspace_file
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

REQS = "/api/projects/shop/requirements"
BRANCH = "limo/RQ-2"
TAX_MAP = (
    "requirement: RQ-2\ntickets:\n  - id: TKT-4\n    title: Tax is shown\n    scope: [api]\n"
    "    scenarios: [SC-4]\n    depends_on: []\n"
)


def _origin(tmp_path: Path, *args: str) -> str:
    git = ["git", "--git-dir", str(tmp_path / "shop.git")]
    return subprocess.run([*git, *args], capture_output=True, text=True, check=False).stdout


def _files(tmp_path: Path, ref: str) -> list[str]:
    return _origin(tmp_path, "ls-tree", "-r", "--name-only", ref, "--", "work/requirements/RQ-2").split()


def _write(path: str, content: str, tool_id: str) -> LlmResponse:
    return tool_use("write_file", {"path": path, "content": content}, tool_id)


def _spec_outputs() -> list[LlmResponse]:
    folder = "work/requirements/RQ-2"
    feature = "Feature: Tax\n\n  @SC-4 @REQ-4\n  Scenario: Tax is shown\n    Given a cart\n"
    return [
        _write(f"{folder}/questions.md", "# Open Questions — RQ-2\n<!-- none -->\n", "tu_0"),
        _write(f"{folder}/reqs.md", "# RQ-2 — Tax on the cart\n- REQ-4 [F] the cart shows tax\n", "tu_1"),
        _write(f"{folder}/scenarios/tax.feature", feature, "tu_2"),
        _write(f"{folder}/map.yaml", TAX_MAP, "tu_3"),
        final(),
    ]


def _create(client: TestClient, body: str = "Show tax on the cart.") -> dict[str, Any]:
    r = client.post(REQS, json={"body": body})
    assert r.status_code == 201, r.text
    return dict(r.json())


def test_intake_and_edits_push_the_request_to_its_branch(client: TestClient, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path, queue=False)
    review = _create(client)["review"]
    assert (review["branch"], review["pushed"], review["state"], review["mr_url"]) == (
        BRANCH,
        True,
        "open",
        None,
    )
    assert _files(tmp_path, BRANCH) == ["work/requirements/RQ-2/request.md"]
    assert _files(tmp_path, "main") == []
    assert client.put(f"{REQS}/RQ-2", json={"body": "Show VAT."}).status_code == 200
    log = _origin(tmp_path, "log", "--format=%s", BRANCH).splitlines()
    assert log[:2] == ["RQ-2: request edited", "RQ-2: request"]
    assert "Show VAT." in _origin(tmp_path, "show", f"{BRANCH}:work/requirements/RQ-2/request.md")
    assert client.delete(f"{REQS}/RQ-2").status_code == 204
    assert BRANCH not in _origin(tmp_path, "branch", "--format=%(refname:short)").split()


@pytest.mark.parametrize("settings", [{"wait_for_requirement_merge": True}], indirect=True)
def test_spec_pushes_its_files_and_tickets_wait_for_the_merged_mr(
    client: TestClient, llm: FakeLlm, host: FakeHost, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path, queue=False)
    _create(client)
    llm.script = _spec_outputs()
    r = client.post(f"{REQS}/RQ-2/spec")
    assert r.status_code == 202
    wait_run(client, r.json()["id"])
    detail = client.get(f"{REQS}/RQ-2").json()
    assert detail["status"] == "ticketed"
    assert _files(tmp_path, BRANCH) == [
        "work/requirements/RQ-2/map.yaml",
        "work/requirements/RQ-2/questions.md",
        "work/requirements/RQ-2/reqs.md",
        "work/requirements/RQ-2/request.md",
        "work/requirements/RQ-2/scenarios/tax.feature",
    ]
    assert _origin(tmp_path, "log", "-1", "--format=%s", BRANCH).strip() == "RQ-2: spec"
    assert client.put("/api/projects/shop/board/queue/TKT-4").status_code == 200
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", "# plan\n")
    assert client.post("/api/projects/shop/step").json()["reason"] == "requirement_unmerged"

    r = client.post(f"{REQS}/RQ-2/mr")
    assert r.status_code == 200, r.text
    assert r.json()["review"]["mr_url"] == "https://host.example/mr/1"
    mr = host.mrs[1]
    assert (mr.branch, mr.base, mr.title) == (BRANCH, "main", "RQ-2: Tax on the cart")
    host.merge(1)
    assert client.post("/api/projects/shop/poll").status_code == 200
    assert client.get(f"{REQS}/RQ-2").json()["review"]["state"] == "merged"
    llm.script = [final()]
    step = client.post("/api/projects/shop/step").json()
    assert step["reason"] == "started"
    assert (step["run"]["agent"], step["run"]["ticket"]) == ("plan", "TKT-4")  # a re-plan: it has one
    wait_run(client, step["run"]["id"])


def test_a_failed_push_keeps_the_step_and_push_again_sends_it(client: TestClient, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path, queue=False)
    hook = tmp_path / "shop.git" / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho protected branch >&2\nexit 1\n")
    hook.chmod(0o755)
    review = _create(client)["review"]
    assert review["pushed"] is False
    assert "protected branch" in review["error"]
    assert client.post(f"{REQS}/RQ-2/mr").json()["error"]["code"] == "branch_not_pushed"
    assert client.post(f"{REQS}/RQ-2/push").status_code == 502
    hook.unlink()
    r = client.post(f"{REQS}/RQ-2/push")
    assert r.status_code == 200, r.text
    assert (r.json()["review"]["pushed"], r.json()["review"]["error"]) == (True, None)
    assert _files(tmp_path, BRANCH) == ["work/requirements/RQ-2/request.md"]


def test_spec_starts_on_the_latest_default_branch(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """A merged MR (here the architecture snapshot) is on origin's main but not yet in Limo's clone: Create
    tickets fast-forwards the clone first, so spec reads context/."""
    add_cart_project(client, tmp_path, queue=False)
    _create(client)
    other = tmp_path / "elsewhere"
    run = ["git", "-C", str(other)]
    subprocess.run(["git", "clone", "-q", str(tmp_path / "shop.git"), str(other)], check=True)
    (other / "context").mkdir()
    (other / "context" / "INDEX.md").write_text("# Shop index\n")
    subprocess.run([*run, "add", "context"], check=True)
    subprocess.run(
        [*run, "-c", "user.name=t", "-c", "user.email=t@x", "commit", "-qm", "snapshot"], check=True
    )
    subprocess.run([*run, "push", "-q", "origin", "HEAD:main"], check=True)
    llm.script = [tool_use("read_file", {"path": "context/INDEX.md"}, "tu_r"), *_spec_outputs()]
    r = client.post(f"{REQS}/RQ-2/spec")
    assert r.status_code == 202
    wait_run(client, r.json()["id"])
    assert "# Shop index" in str(llm.requests[1].messages)


def test_by_default_tickets_are_planned_before_their_requirement_mr_merges(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """LIMO_WAIT_FOR_REQUIREMENT_MERGE is off by default: queued tickets plan while the RQ MR is open."""
    add_cart_project(client, tmp_path, queue=False)
    _create(client)
    llm.script = _spec_outputs()
    wait_run(client, client.post(f"{REQS}/RQ-2/spec").json()["id"])
    assert client.get(f"{REQS}/RQ-2").json()["review"]["state"] == "open"
    assert client.put("/api/projects/shop/board/queue/TKT-4").status_code == 200
    llm.script = [final()]
    run = client.post("/api/projects/shop/plan").json()
    assert (run["agent"], run["note"]) == ("plan", "TKT-4")
    wait_run(client, run["id"])
