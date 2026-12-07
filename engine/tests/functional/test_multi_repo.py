from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import (
    add_cart_project,
    get_status,
    make_empty_bare_repo,
    make_git_repo,
    set_auto_merge,
    set_status,
    ticket_dir,
    wait_run,
    write_workspace_file,
)
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, blocking_build, final, tool_use

S = "/api/projects/shop/step"
WEB_INDEX = "# web\nReact front end.\n"
PART_MAP = """requirement: RQ-1
tickets:
  - id: TKT-1
    title: Cart shows a total
    scope: [api]
    scenarios: [SC-1]
    depends_on: []
  - id: TKT-2
    title: Cart total includes tax
    scope: [api]
    scenarios: [SC-2]
    depends_on: [TKT-1]
  - id: TKT-3
    title: Cart can be emptied
    scope: [api]
    scenarios: [SC-3]
    depends_on: []
  - id: TKT-4
    title: Cart total on the page
    scope: [ui]
    scenarios: []
    depends_on: [TKT-1]
    part_of: TKT-1
"""


def _plan(repo: str) -> str:
    return f"---\nticket: TKT-1\nrun: all\nrepo: {repo}\n---\n# plan\n\n## Context pack\n\n## Steps\n"


def _add_web(client: TestClient, tmp_path: Path) -> str:
    url = make_git_repo(tmp_path, "web", {"context/INDEX.md": WEB_INDEX, "src/app.ts": "export {}\n"})
    r = client.post("/api/projects/shop/repos", json={"name": "web", "git_url": url, "host": "github"})
    assert r.status_code == 201, r.text
    return url


def _step(client: TestClient) -> dict[str, Any]:
    r = client.post(S)
    assert r.status_code == 200, r.text
    return dict(r.json())


def _made_from(settings: Settings, ticket: str) -> str:
    return (ticket_dir(settings, "shop", ticket) / ".git").read_text()


def test_ft_30_1_add_list_and_remove_repos(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    """FT-30.1 a second repo is cloned and listed after the first; duplicate and reserved names are refused;
    the first repo cannot be removed alone; the second can."""
    add_cart_project(client, tmp_path)
    url = _add_web(client, tmp_path)
    repos = client.get("/api/projects/shop/repos").json()
    assert [(r["name"], r["primary"], r["default_branch"]) for r in repos] == [
        ("shop", True, "main"),
        ("web", False, "main"),
    ]
    assert (Path(repos[1]["workspace"]) / "src/app.ts").exists()
    body = {"name": "web", "git_url": url, "host": "github"}
    r = client.post("/api/projects/shop/repos", json=body)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "repo_exists")
    r = client.post("/api/projects/shop/repos", json={**body, "name": "work"})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "reserved_name")
    r = client.delete("/api/projects/shop/repos/shop")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "primary_repo")
    assert client.delete("/api/projects/shop/repos/web").status_code == 204
    assert [r["name"] for r in client.get("/api/projects/shop/repos").json()] == ["shop"]
    assert not Path(repos[1]["workspace"]).exists()


def test_ft_30_2_test_before_adding(client: TestClient, host: FakeHost, tmp_path: Path) -> None:
    """FT-30.2 Test checks a URL without cloning: reachable, empty and missing repos; a host error fails
    host and push."""
    url = make_git_repo(tmp_path, "web", {"README.md": "web\n"})
    report = client.post("/api/projects/check", json={"git_url": url, "host": "github"}).json()
    assert report["ok"] is True
    assert [c["name"] for c in report["checks"]] == ["git", "host", "push"]
    empty = make_empty_bare_repo(tmp_path, "empty")
    git = client.post("/api/projects/check", json={"git_url": empty, "host": "github"}).json()["checks"][0]
    assert (git["ok"], git["detail"]) == (False, "the repo has no commits yet; push one first")
    missing = (tmp_path / "nope.git").as_uri()
    host.fail_next.add("repo_access")
    report = client.post("/api/projects/check", json={"git_url": missing, "host": "github"}).json()
    assert [c["ok"] for c in report["checks"]] == [False, False, False]
    assert report["checks"][0]["detail"].startswith("git could not reach the repo: ")
    assert "nope.git" in report["checks"][0]["detail"]  # git's own reason
    r = client.post("/api/projects", json={"name": "nope", "git_url": missing, "host": "github"})
    assert r.json()["error"]["message"].startswith("could not clone the repository: ")
    assert client.get("/api/projects").json() == []


def test_ft_30_3_plan_works_in_a_view_of_every_repo(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """FT-30.3 in a multi-repo project the plan reads every repo through its view, may write only under
    work/, and the repo its plan names gets the ticket's worktree."""
    add_cart_project(client, tmp_path)
    _add_web(client, tmp_path)
    llm.script = [
        tool_use("read_file", {"path": "web/src/app.ts"}),
        tool_use("write_file", {"path": "web/src/app.ts", "content": "x"}),
        tool_use("write_file", {"path": "work/plans/TKT-1.md", "content": _plan("web")}),
        tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=planned"]}),
        final(),
    ]
    plan = _step(client)["run"]
    assert wait_run(client, plan["id"])["status"] == "succeeded"
    calls = client.get(f"/api/runs/{plan['id']}/tool-calls").json()
    statuses = {(c["name"], c["target"]): c["status"] for c in calls}
    assert statuses[("preload", "web/context/INDEX.md")] == "ok"
    assert statuses[("read_file", "web/src/app.ts")] == "ok"
    assert statuses[("write_file", "web/src/app.ts")] == "rejected"
    assert "repos: shop, web" in llm.requests[0].messages[0]["content"]

    llm.script = [final()]
    build = _step(client)["run"]
    assert build["agent"] == "build"
    wait_run(client, build["id"])
    assert "repos/shop/web/.git/worktrees/TKT-1" in _made_from(settings, "TKT-1")
    assert (ticket_dir(settings, "shop", "TKT-1") / "src/app.ts").exists()
    assert (ticket_dir(settings, "shop", "TKT-1") / "work/plans/TKT-1.md").exists()
    board = client.get("/api/projects/shop/board").json()
    assert next(t for t in board["tickets"] if t["id"] == "TKT-1")["repo"] == "web"


def test_ft_30_4_mr_opens_on_the_ticket_repo(
    client: TestClient, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """FT-30.4 a ticket planned for the second repo ships to that repo: its MR/PR is on that repo's URL."""
    add_cart_project(client, tmp_path)
    web = _add_web(client, tmp_path)
    set_auto_merge(client, "web")
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", _plan("web"))
    set_status(settings, "shop", "TKT-1", "review")
    assert _step(client)["reason"] == "shipped"
    assert host.mrs[1].git_url == web
    assert ("enable_auto_merge", 1) in host.calls


@pytest.mark.parametrize("settings", [{"max_concurrent_tickets": 2}], indirect=True)
def test_ft_30_5_parts_build_in_parallel_in_their_repos(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """FT-30.5 a ticket split into parts: both parts build at the same time, each in its own repo, and count
    as one active ticket (no other ticket is planned meanwhile)."""
    add_cart_project(client, tmp_path)
    _add_web(client, tmp_path)
    write_workspace_file(settings, "shop", "work/requirements/RQ-1/map.yaml", PART_MAP)
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", _plan("shop"))
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", _plan("web").replace("TKT-1", "TKT-4"))
    set_status(settings, "shop", "TKT-1", "planned")
    set_status(settings, "shop", "TKT-4", "planned")
    llm.responder = blocking_build(settings.skills_dir, 1.0)
    first, second = _step(client)["run"], _step(client)["run"]
    assert {first["ticket"], second["ticket"]} == {"TKT-1", "TKT-4"}
    assert client.get(f"/api/runs/{first['id']}").json()["status"] in ("queued", "running")
    assert _step(client)["reason"] == "run_active"
    wait_run(client, first["id"])
    wait_run(client, second["id"])
    assert "workspaces/shop/.git/worktrees/TKT-1" in _made_from(settings, "TKT-1")
    assert "repos/shop/web/.git/worktrees/TKT-4" in _made_from(settings, "TKT-4")


def test_ft_30_6_part_waits_for_its_dependency_to_merge(
    client: TestClient, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """FT-30.6 a part's PR opens without auto-merge while its depends_on ticket is not done; once that one
    merges, polling turns auto-merge on."""
    add_cart_project(client, tmp_path)
    _add_web(client, tmp_path)
    set_auto_merge(client)
    set_auto_merge(client, "web")
    write_workspace_file(settings, "shop", "work/requirements/RQ-1/map.yaml", PART_MAP)
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", _plan("shop"))
    write_workspace_file(settings, "shop", "work/plans/TKT-4.md", _plan("web").replace("TKT-1", "TKT-4"))
    set_status(settings, "shop", "TKT-4", "review")
    assert _step(client)["reason"] == "shipped"
    assert [c for c in host.calls if c[0] == "enable_auto_merge"] == []
    set_status(settings, "shop", "TKT-1", "review")
    assert _step(client)["reason"] == "shipped"
    assert [c for c in host.calls if c[0] == "enable_auto_merge"] == [("enable_auto_merge", 2)]
    host.merge(2)
    client.post("/api/projects/shop/poll")
    assert get_status(settings, "shop", "TKT-1") == "done"
    client.post("/api/projects/shop/poll")
    assert ("enable_auto_merge", 1) in host.calls


def test_ft_30_7_architecture_runs_per_repo(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """FT-30.7 an architecture run for the second repo works in that repo and pushes its context/ there;
    the overview of each repo lists only its own files and runs."""
    add_cart_project(client, tmp_path)
    _add_web(client, tmp_path)
    llm.script = [tool_use("write_file", {"path": "context/stack.md", "content": "# web stack\n"}), final()]
    r = client.post("/api/projects/shop/architecture/runs?repo=web", json={"mode": "refresh"})
    assert r.status_code == 202, r.text
    assert r.json()["args"] == "refresh repo=web"
    assert wait_run(client, r.json()["id"])["status"] == "succeeded"
    web = client.get("/api/projects/shop/architecture?repo=web").json()
    assert "context/stack.md" in [f["path"] for f in web["files"]]
    assert [run["run"]["id"] for run in web["runs"]] == [r.json()["id"]]
    assert client.get("/api/projects/shop/architecture").json()["runs"] == []
    doc = client.get("/api/projects/shop/architecture/file?repo=web&path=context/stack.md").json()
    assert doc["content"] == "# web stack\n"


def test_ft_30_8_pending_adr_moves_into_the_worktree(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """FT-30.8 an ADR record a multi-repo plan left in work/adr/<repo>/ lands in the checkout of that repo
    of the ticket its `source:` names, when that worktree is made; another ticket's record stays pending."""
    add_cart_project(client, tmp_path)
    _add_web(client, tmp_path)
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", _plan("web"))
    mine = "# ADR-1\nstatus: proposed\nsource: TKT-1\n"
    write_workspace_file(settings, "shop", "work/adr/web/ADR-1.md", mine)
    write_workspace_file(settings, "shop", "work/adr/web/ADR-2.md", "# ADR-2\nsource: TKT-12 (RQ-3)\n")
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [final()]
    wait_run(client, _step(client)["run"]["id"])
    adrs = ticket_dir(settings, "shop", "TKT-1") / "context/adr"
    assert (adrs / "ADR-1.md").read_text() == mine
    assert not (adrs / "ADR-2.md").exists()
    assert not (settings.workspaces_dir / "shop/work/adr/web/ADR-1.md").exists()
    assert (settings.workspaces_dir / "shop/work/adr/web/ADR-2.md").is_file()


def test_ft_30_12_a_repo_with_its_own_mise_config_clones(client: TestClient, tmp_path: Path) -> None:
    """FT-30.12 git runs without mise: a target repo with its own mise.toml (untrusted, so `mise exec` would
    refuse) still clones."""
    files = {"mise.toml": '[env]\nLIMO_PROBE = "1"\n', "README.md": "authz\n"}  # untrusted: mise refuses
    url = make_git_repo(tmp_path, "authz", files)
    r = client.post("/api/projects", json={"name": "authz", "git_url": url, "host": "gitlab"})
    assert r.status_code == 201, r.text
    assert r.json()["default_branch"] == "main"
