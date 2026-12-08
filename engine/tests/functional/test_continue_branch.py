"""Work already started on an imported issue: the import records its branch (and open MR/PR) with a digest in
started.md, spec's ticket for it continues that branch, and shipping pushes on top of it and takes the MR/PR
over without rewriting its title or description."""

import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.hosts.ports import LIMO_MARK, LinkedWork
from tests.builders import CART_PLAN, add_cart_project, set_status, ticket_dir, wait_run, write_workspace_file
from tests.fakes.host import FakeHost, FakeMr
from tests.fakes.llm import FakeLlm, final, tool_use
from tests.functional.test_requirements import TAX_FEATURE, TAX_MAP, TAX_REQS, _ticket_outputs

REQS = "/api/projects/shop/requirements"
STEP = "/api/projects/shop/step"
BRANCH = "7-tax"
NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)


def _push_branch(tmp_path: Path, branch: str = BRANCH) -> None:
    """A human started the work: branch `branch` on origin with one commit."""
    clone = tmp_path / "human"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "shop.git"), str(clone)], check=True)
    git = ["git", "-C", str(clone), "-c", "user.name=ann", "-c", "user.email=ann@x"]
    subprocess.run([*git, "checkout", "-q", "-b", branch], check=True)
    (clone / "src" / "tax.py").write_text("RATE = 0.2\n")
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "tax rate"], check=True)
    subprocess.run([*git, "push", "-q", "origin", branch], check=True)


def _import(client: TestClient, host: FakeHost, settings: Settings, tmp_path: Path, pr: int = 0) -> int:
    add_cart_project(client, tmp_path, queue=False)
    for ticket in ("TKT-1", "TKT-2", "TKT-3"):
        set_status(settings, "shop", ticket, "done")
    _push_branch(tmp_path)
    number = host.add_issue("Tax on the cart", "Show tax.")
    url = f"https://host.example/mr/{pr}" if pr else ""
    host.issues[number].linked = [LinkedWork("main"), LinkedWork(BRANCH, pr, url)]
    assert client.post(f"{REQS}/import", json={"issue": str(number)}).status_code == 201
    return number


def test_import_records_the_branch_already_started_and_its_digest(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Path
) -> None:
    _import(client, host, settings, tmp_path, pr=9)

    detail = client.get(f"{REQS}/RQ-2").json()
    assert detail["source"]["branch"] == BRANCH  # the default branch is never taken
    assert detail["source"]["pr"] == 9
    assert "Work already started: branch `7-tax` with open MR/PR #9" in detail["body"]
    started = next(f["content"] for f in detail["files"] if f["path"] == "started.md")
    assert "- " in started and "tax rate (ann)" in started
    assert "src/tax.py" in started
    assert "+RATE = 0.2" in started


def test_a_linked_branch_origin_does_not_have_is_left_out(
    client: TestClient, host: FakeHost, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("Tax", "Show tax.")
    host.issues[number].linked = [LinkedWork("gone")]

    assert client.post(f"{REQS}/import", json={"issue": str(number)}).status_code == 201

    detail = client.get(f"{REQS}/RQ-2").json()
    assert detail["source"]["branch"] == ""
    assert not any(f["path"] == "started.md" for f in detail["files"])


def test_a_host_that_cannot_list_linked_work_still_imports(
    client: TestClient, host: FakeHost, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path, queue=False)
    number = host.add_issue("Tax", "Show tax.")
    host.fail_next.add("linked_work")

    assert client.post(f"{REQS}/import", json={"issue": str(number)}).status_code == 201


def _spec_and_build(client: TestClient, llm: FakeLlm, settings: Settings, map_yaml: str = TAX_MAP) -> None:
    outputs = _ticket_outputs()
    outputs[3] = tool_use(
        "write_file", {"path": "work/requirements/RQ-2/map.yaml", "content": map_yaml}, "tu_3"
    )
    llm.script = outputs
    run = client.post(f"{REQS}/RQ-2/spec").json()
    wait_run(client, run["id"])
    assert client.get(f"{REQS}/RQ-2").json()["status"] == "ticketed"
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", CART_PLAN.replace("TKT-1", "TKT-4"))
    set_status(settings, "shop", "TKT-4", "planned")
    llm.script = [
        tool_use(
            "write_file",
            {
                "path": "src/tax.py",
                "content": "RATE = 0.2\n\n\ndef tax(x: int) -> float:\n    return x * RATE\n",
            },
        ),
        tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-4", "status=built"]}),
        final(),
    ]
    run = client.post(STEP).json()["run"]
    assert run["ticket"] == "TKT-4"
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "shipped"


def _origin_log(tmp_path: Path, branch: str) -> list[str]:
    out = subprocess.run(
        ["git", "--git-dir", str(tmp_path / "shop.git"), "log", "--format=%s", branch],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.splitlines()


@NO_VERIFY
def test_the_only_ticket_builds_on_the_branch_and_takes_its_pr_over(
    client: TestClient, llm: FakeLlm, host: FakeHost, settings: Settings, tmp_path: Path
) -> None:
    _import(client, host, settings, tmp_path, pr=1)
    host.mrs[1] = FakeMr(
        branch=BRANCH,
        base="main",
        title="WIP tax",
        git_url=str(tmp_path / "shop.git"),
        description="Ann's notes",
    )

    _spec_and_build(client, llm, settings)

    worktree = ticket_dir(settings, "shop", "TKT-4")
    head = subprocess.run(
        ["git", "-C", str(worktree), "branch", "--show-current"], capture_output=True, text=True
    )
    assert head.stdout.strip() == BRANCH
    log = _origin_log(tmp_path, BRANCH)
    assert log[-2:] == ["tax rate", "init"]  # Ann's commit kept: the agent's go on top
    assert len(log) > 2
    assert not any(c == ("open_merge_request", "limo/TKT-4") for c in host.calls)
    assert len(host.mrs) == 1
    mr = host.mrs[1]
    assert (mr.title, mr.description) == ("WIP tax", "Ann's notes")
    assert any(n.body.startswith(f"{LIMO_MARK}\nThe agent continues this work as TKT-4") for n in mr.notes)


@NO_VERIFY
def test_a_bare_branch_gets_an_mr_opened_from_it(
    client: TestClient, llm: FakeLlm, host: FakeHost, settings: Settings, tmp_path: Path
) -> None:
    _import(client, host, settings, tmp_path)

    _spec_and_build(client, llm, settings)

    assert ("open_merge_request", BRANCH) in host.calls
    assert "## Problem" in host.mrs[1].description  # the agent's own MR: described as usual


@NO_VERIFY
def test_spec_picks_which_of_several_tickets_continues_the_branch(
    client: TestClient, llm: FakeLlm, host: FakeHost, settings: Settings, tmp_path: Path
) -> None:
    _import(client, host, settings, tmp_path)
    folder = "work/requirements/RQ-2"
    reqs = TAX_REQS + "- REQ-5 [F] the tax is stored\n"
    feature = TAX_FEATURE + "\n  @SC-5 @REQ-5\n  Scenario: Tax is stored\n    Given a cart\n"
    two = TAX_MAP + (
        "  - id: TKT-5\n    title: Tax is stored\n    scope: [api]\n    scenarios: [SC-5]\n"
        "    depends_on: []\n"
        f"    continues: {BRANCH}\n"
    )
    outputs = _ticket_outputs()
    outputs[1] = tool_use("write_file", {"path": f"{folder}/reqs.md", "content": reqs}, "tu_1")
    outputs[2] = tool_use(
        "write_file", {"path": f"{folder}/scenarios/tax.feature", "content": feature}, "tu_2"
    )
    outputs[3] = tool_use("write_file", {"path": f"{folder}/map.yaml", "content": two}, "tu_3")
    llm.script = outputs
    wait_run(client, client.post(f"{REQS}/RQ-2/spec").json()["id"])
    detail: dict[str, Any] = client.get(f"{REQS}/RQ-2").json()
    assert detail["status"] == "ticketed", detail["error"]

    for ticket in ("TKT-4", "TKT-5"):
        set_status(settings, "shop", ticket, "planned")
        write_workspace_file(settings, "shop", f"work/plans/{ticket}.md", CART_PLAN.replace("TKT-1", ticket))
    llm.script = [tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-4", "status=built"]}), final()]
    wait_run(client, client.post(STEP).json()["run"]["id"])

    def branch(ticket: str) -> str:
        out = subprocess.run(
            ["git", "-C", str(ticket_dir(settings, "shop", ticket)), "branch", "--show-current"],
            capture_output=True,
            text=True,
        )
        return out.stdout.strip()

    assert branch("TKT-4") == "limo/TKT-4"  # only the ticket spec marked continues the branch
