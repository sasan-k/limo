import subprocess
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from limo.executor.local import LocalExecutor
from limo.projects.repo import ProjectRepo
from limo.vcs.git import GitOps
from limo.vcs.worktrees import TicketWorkspaces
from tests.builders import CART_PLAN, add_cart_project, set_status, ticket_dir, wait_run
from tests.fakes.llm import FakeLlm, tool_use


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def _step(client: TestClient) -> dict[str, Any]:
    r = client.post("/api/projects/shop/step")
    assert r.status_code == 200
    return r.json()


def _worktrees(settings: Settings) -> TicketWorkspaces:
    return TicketWorkspaces(GitOps(LocalExecutor(path_prefix=settings.scripts_dir), 60), settings.tickets_dir)


def test_ft_20_1_ticket_stage_runs_in_its_own_worktree(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """FT-20.1 a build runs in the ticket's worktree on limo/TKT-1: it reads the plan through the shared
    work/ link and its code edit stays out of the project workspace, which stays on main."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [
        tool_use("read_file", {"path": "work/plans/TKT-1.md"}),
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 7\n"}),
    ]
    run = _step(client)["run"]
    assert run["agent"] == "build"
    wait_run(client, run["id"])
    assert llm.requests[1].messages[-1]["content"][0]["content"] == CART_PLAN
    worktree = ticket_dir(settings, "shop", "TKT-1")
    project = settings.workspaces_dir / "shop"
    assert _git(worktree, "rev-parse", "--abbrev-ref", "HEAD").strip() == "limo/TKT-1"
    assert (worktree / "work").resolve() == (project / "work").resolve()
    assert "return 7" in (worktree / "src/cart.py").read_text()
    assert "return 0" in (project / "src/cart.py").read_text()
    assert _git(project, "rev-parse", "--abbrev-ref", "HEAD").strip() == "main"


def test_ft_20_2_tickets_never_share_code_but_share_work(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-20.2 two tickets' worktrees keep code edits apart; work/ written through one is seen by all."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    trees = _worktrees(settings)
    one, three = trees.ensure(project, "TKT-1"), trees.ensure(project, "TKT-3")
    assert trees.ensure(project, "TKT-1") == one
    (one / "src/cart.py").write_text("edited\n")
    (one / "work/reports").mkdir(parents=True, exist_ok=True)
    (one / "work/reports/note.md").write_text("shared\n")
    assert "return 0" in (three / "src/cart.py").read_text()
    assert (three / "work/reports/note.md").read_text() == "shared\n"
    assert (settings.workspaces_dir / "shop" / "work/reports/note.md").read_text() == "shared\n"
    assert trees.tickets(project) == ["TKT-1", "TKT-3"]


def test_ft_20_3_finished_ticket_worktree_is_removed_and_work_kept(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-20.3 once TKT-1 is abandoned (or done) the next step deletes its worktree; its branch and the
    shared work/ dir stay."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    worktree = _worktrees(settings).ensure(project, "TKT-1")
    (worktree / "src/cart.py").write_text("half done\n")
    set_status(settings, "shop", "TKT-1", "abandoned")
    _step(client)
    assert not worktree.exists()
    workspace = settings.workspaces_dir / "shop"
    assert "limo/TKT-1" in _git(workspace, "branch", "--list", "limo/TKT-1")
    assert (workspace / "work/plans/TKT-1.md").read_text() == CART_PLAN
    assert (workspace / "work/requirements/RQ-1/map.yaml").is_file()


def test_ft_20_4_paths_through_the_work_link_cannot_escape(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """FT-20.4 in a worktree, a path that climbs out through the work/ link is rejected."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [tool_use("read_file", {"path": "work/../../shop/src/cart.py"})]
    wait_run(client, _step(client)["run"]["id"])
    result = llm.requests[1].messages[-1]["content"][0]
    assert result["is_error"] is True
    assert "outside workspace" in result["content"]


def test_worktree_links_installed_dependencies_and_removal_keeps_them(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """A ticket worktree uses the workspace's installed node_modules (a fresh checkout has none), also when
    the worktree was made before they were installed; removing the worktree leaves the workspace's copy."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    trees = _worktrees(settings)
    worktree = trees.ensure(project, "TKT-1")
    assert not (worktree / "node_modules").exists()
    installed = settings.workspaces_dir / "shop" / "node_modules"
    (installed / ".bin").mkdir(parents=True)
    (installed / ".bin" / "tsc").write_text("#!/bin/sh\n")
    trees.ensure(project, "TKT-1")
    assert (worktree / "node_modules" / ".bin" / "tsc").is_file()
    trees.remove(project, "TKT-1")
    assert not worktree.exists()
    assert (installed / ".bin" / "tsc").is_file()
