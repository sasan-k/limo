import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.executor.local import LocalExecutor
from limo.projects.repo import ProjectRepo, RepoRepo
from limo.projects.ticket_repos import ProjectRepos
from limo.vcs.git import GitOps
from limo.vcs.worktrees import TicketWorkspaces
from tests.builders import CART_PLAN, add_cart_project, set_status, ticket_dir, wait_run
from tests.fakes.llm import FakeLlm, blocking_build, resolver_responder, tool_use


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def _step(client: TestClient) -> dict[str, Any]:
    r = client.post("/api/projects/shop/step")
    assert r.status_code == 200
    return r.json()


def _worktrees(settings: Settings) -> TicketWorkspaces:
    git = GitOps(LocalExecutor(path_prefix=settings.scripts_dir), 60)
    return TicketWorkspaces(git, settings.tickets_dir, ProjectRepos(RepoRepo(settings.db_path)))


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


def test_a_finished_tickets_leftover_folder_git_no_longer_tracks_is_deleted(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """A done ticket's worktree folder that git no longer knows ("is not a working tree": pruned or half
    removed) is deleted on the next step instead of failing every runner step of the project; the shared
    work/ dir it linked to stays."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    worktree = _worktrees(settings).ensure(project, "TKT-1")
    workspace = settings.workspaces_dir / "shop"
    _git(workspace, "worktree", "remove", "--force", str(worktree))
    (worktree / "src").mkdir(parents=True)
    (worktree / "src/cart.py").write_text("left behind\n")
    (worktree / "work").symlink_to(workspace / "work")
    set_status(settings, "shop", "TKT-1", "done")
    assert _step(client)["reason"] != "error"
    assert not worktree.exists()
    assert (workspace / "work/plans/TKT-1.md").read_text() == CART_PLAN


@pytest.mark.parametrize("settings", [{"max_concurrent_tickets": 2}], indirect=True)
def test_a_worktree_stays_while_a_run_of_its_finished_ticket_is_under_way(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """The MR merged by hand during a fix pass makes the ticket done while Build still works in its
    worktree: the worktree is kept until that run ends, then removed on the next step."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    worktree = _worktrees(settings).ensure(project, "TKT-1")
    llm.responder = blocking_build(settings.skills_dir, 1.0)
    r = client.post("/api/projects/shop/runs", json={"agent": "build", "ticket": "TKT-1"})
    set_status(settings, "shop", "TKT-1", "done")
    assert _step(client)["reason"] != "run_active"  # a free slot: the step reaches the worktree cleanup
    assert (worktree / ".git").is_file()  # still a worktree: the run works in it
    wait_run(client, r.json()["id"])
    _step(client)
    assert not worktree.exists()


def test_ft_20_4_build_reads_outside_its_worktree(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """FT-20.4 Build has full control: a path that climbs out of its worktree (here through the work/ link,
    as through node_modules or to a tool install) is read, never refused."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [tool_use("read_file", {"path": "work/../../shop/src/cart.py"})]
    wait_run(client, _step(client)["run"]["id"])
    result = llm.requests[1].messages[-1]["content"][0]
    assert result["is_error"] is False
    assert "def total" in result["content"]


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


def _leftover_build(client: TestClient, settings: Settings, tmp_path: Path, run_mode: str) -> Path:
    """TKT-1 planned with `run: <run_mode>`, its worktree holding an earlier try's edit and the plan's ADR."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    worktree = _worktrees(settings).ensure(project, "TKT-1")
    (worktree / "src/cart.py").write_text("left by an earlier try\n")
    (worktree / "src/ahead.py").write_text("a later step, written early\n")
    (worktree / "context/adr").mkdir(parents=True, exist_ok=True)
    (worktree / "context/adr/ADR-9.md").write_text("# ADR-9\nstatus: proposed\n")
    plan = settings.workspaces_dir / "shop" / "work/plans/TKT-1.md"
    plan.write_text(f"---\nticket: TKT-1\nrun: {run_mode}\n---\n{CART_PLAN}")
    set_status(settings, "shop", "TKT-1", "planned")
    return worktree


def test_full_rebuild_starts_from_clean_code(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """A build whose plan says `run: all` starts from the branch: earlier tries' uncommitted code is dropped;
    the plan's ADR record and the shared work/ stay."""
    worktree = _leftover_build(client, settings, tmp_path, "all")
    assert _step(client)["run"]["agent"] == "build"
    assert "return 0" in (worktree / "src/cart.py").read_text()
    assert not (worktree / "src/ahead.py").exists()
    assert (worktree / "context/adr/ADR-9.md").is_file()
    assert (worktree / "work/plans/TKT-1.md").is_file()


def test_resumed_build_keeps_earlier_steps(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """A build resuming mid-plan (`run: from-STEP-n`) keeps what earlier steps wrote."""
    worktree = _leftover_build(client, settings, tmp_path, "from-STEP-2")
    assert _step(client)["run"]["agent"] == "build"
    assert (worktree / "src/cart.py").read_text() == "left by an earlier try\n"
    assert (worktree / "src/ahead.py").is_file()


def _push_to_main(tmp_path: Path, files: dict[str, str]) -> None:
    """Another ticket merged: commit `files` on origin's main."""
    clone = tmp_path / f"other-{len(list(tmp_path.glob('other-*')))}"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "shop.git"), str(clone)], check=True)
    for rel, text in files.items():
        (clone / rel).parent.mkdir(parents=True, exist_ok=True)
        (clone / rel).write_text(text)
    _git(clone, "add", ".")
    _git(clone, "-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qm", "other ticket")
    _git(clone, "push", "-q", "origin", "main")


def test_ticket_branch_catches_up_with_main_before_a_stage(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """A ticket branch made before other tickets merged is brought up to main when it merges cleanly,
    work/ files included, and keeps its shared work/ link; a conflicting merge (not kept for Build) is
    aborted, the branch left as it was, and its files returned."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    trees = _worktrees(settings)
    tree = trees.ensure(project, "TKT-1")
    (tree / "ui").mkdir(exist_ok=True)
    (tree / "ui/node_modules").symlink_to(tmp_path, target_is_directory=True)  # like a dependency link
    _push_to_main(tmp_path, {"src/payment.py": "SECRET = 2\n", "work/plans/TKT-9.md": "other plan\n"})
    assert trees.catch_up(project, "TKT-1") == []
    assert (tree / "src/payment.py").read_text() == "SECRET = 2\n"
    assert (tree / "work").is_symlink()
    head = _git(tree, "rev-parse", "HEAD")
    assert trees.catch_up(project, "TKT-1") == []  # up to date
    assert _git(tree, "rev-parse", "HEAD") == head
    (tree / "src/cart.py").write_text("mine\n")
    _git(tree, "-c", "user.name=x", "-c", "user.email=x@x", "commit", "-qam", "ticket work")
    _push_to_main(tmp_path, {"src/cart.py": "theirs\n"})
    head = _git(tree, "rev-parse", "HEAD")
    assert trees.catch_up(project, "TKT-1") == ["src/cart.py"]
    assert _git(tree, "rev-parse", "HEAD") == head
    assert (tree / "src/cart.py").read_text() == "mine\n"
    assert (tree / "work").is_symlink()


def test_uncommitted_code_never_keeps_a_branch_behind_main(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """Uncommitted code of an earlier build try is committed so main still merges in; a full rebuild's reset
    drops that commit again (before any push: back to the main it merged), keeping main's code."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    trees = _worktrees(settings)
    tree = trees.ensure(project, "TKT-1")
    (tree / "src/cart.py").write_text("try 1\n")
    _push_to_main(tmp_path, {"src/payment.py": "SECRET = 2\n"})
    assert trees.catch_up(project, "TKT-1") == []
    assert (tree / "src/payment.py").read_text() == "SECRET = 2\n"
    assert (tree / "src/cart.py").read_text() == "try 1\n"
    assert (
        _git(tree, "status", "--porcelain", "--untracked-files=no", "--", ".", ":(exclude)work").strip() == ""
    )
    trees.reset(project, "TKT-1")
    assert (tree / "src/payment.py").read_text() == "SECRET = 2\n"
    assert "try 1" not in (tree / "src/cart.py").read_text()
    assert (tree / "work").is_symlink()


def test_conflicts_with_main_are_left_for_build(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """Kept for Build, a conflicting merge stays in progress with its markers; a later catch-up leaves it."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    trees = _worktrees(settings)
    tree = trees.ensure(project, "TKT-1")
    (tree / "src/cart.py").write_text("mine\n")  # uncommitted: committed first, then it conflicts
    _push_to_main(tmp_path, {"src/cart.py": "theirs\n"})
    assert trees.catch_up(project, "TKT-1", keep_conflicts=True) == ["src/cart.py"]
    assert "<<<<<<<" in (tree / "src/cart.py").read_text()
    _push_to_main(tmp_path, {"src/payment.py": "SECRET = 3\n"})
    assert trees.catch_up(project, "TKT-1", keep_conflicts=True) == ["src/cart.py"]
    assert "<<<<<<<" in (tree / "src/cart.py").read_text()
    assert (tree / "work").is_symlink()


def test_resolver_checkout_catches_up_and_bundle_says_so(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """Before a resolver run the ticket's checkout merges the latest main, as before a stage, and the
    incident bundle's branch line says it is up to date: the resolver reads current code."""
    add_cart_project(client, tmp_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    tree = _worktrees(settings).ensure(project, "TKT-1")
    _push_to_main(tmp_path, {"src/runs.py": "RUNS = []\n"})
    set_status(settings, "shop", "TKT-1", "blocked")
    llm.responder = resolver_responder(
        settings.skills_dir, '```json\n{"type": "escalate", "summary": "s", "ask": "a"}\n```'
    )
    first = _step(client)
    assert first["reason"] == "resolving"
    wait_run(client, first["run"]["id"])
    assert (tree / "src/runs.py").read_text() == "RUNS = []\n"
    bundle = (settings.workspaces_dir / "shop" / "work/incidents/TKT-1-1.md").read_text()
    assert "- branch: limo/TKT-1: up to date with origin/main" in bundle
