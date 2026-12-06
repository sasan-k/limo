import subprocess
import time
from pathlib import Path
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.executor.local import LocalExecutor
from limo.llm.ports import LlmRequest, LlmResponse
from limo.vcs.git import GitOps
from tests.builders import add_cart_project, make_git_repo, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final

IDENTITY = ["-c", "user.name=t", "-c", "user.email=t@example.com"]


def _add(client: TestClient, tmp_path: Path, name: str = "shop") -> dict[str, str]:
    url = make_git_repo(tmp_path, name, {"README.md": "# shop\n"})
    r = client.post("/api/projects", json={"name": name, "git_url": url, "host": "github"})
    assert r.status_code == 201
    return dict(r.json())


def _push_to_origin(tmp_path: Path, git_url: str, branch: str, files: dict[str, str]) -> None:
    """Another developer pushes `files` to origin's `branch`."""
    other = tmp_path / f"other-{branch}-{len(list(tmp_path.iterdir()))}"
    subprocess.run(["git", "clone", "-q", git_url, str(other)], check=True)
    subprocess.run(["git", "checkout", "-q", "-B", branch], cwd=other, check=True)
    for rel, text in files.items():
        (other / rel).write_text(text)
    subprocess.run(["git", "add", "."], cwd=other, check=True)
    subprocess.run(["git", *IDENTITY, "commit", "-q", "-m", "change"], cwd=other, check=True)
    subprocess.run(["git", "push", "-q", "origin", branch], cwd=other, check=True)


def test_ft_1_12_connection_all_ok(client: TestClient, host: FakeHost, tmp_path: Path) -> None:
    """FT-1.12 test connection: git reaches origin, the host API sees the repo, the token may push."""
    _add(client, tmp_path)
    r = client.get("/api/projects/shop/repos/shop/connection")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert [(c["name"], c["ok"]) for c in r.json()["checks"]] == [
        ("git", True),
        ("host", True),
        ("push", True),
    ]


def test_ft_1_13_connection_reports_failures(client: TestClient, host: FakeHost, tmp_path: Path) -> None:
    """FT-1.13 a read-only token fails the push check; a host error fails host and push; a missing
    origin fails git. The report is still 200."""
    project = _add(client, tmp_path)
    host.can_push = False
    checks = client.get("/api/projects/shop/repos/shop/connection").json()
    assert checks["ok"] is False
    assert [(c["name"], c["ok"]) for c in checks["checks"]] == [
        ("git", True),
        ("host", True),
        ("push", False),
    ]

    host.fail_next.add("repo_access")
    checks = client.get("/api/projects/shop/repos/shop/connection").json()["checks"]
    assert [(c["name"], c["ok"]) for c in checks] == [("git", True), ("host", False), ("push", False)]
    assert checks[1]["detail"] == "fake failure"

    bare = Path(urlparse(project["git_url"]).path)
    bare.rename(bare.with_name("moved.git"))
    git = client.get("/api/projects/shop/repos/shop/connection").json()["checks"][0]
    assert (git["name"], git["ok"], git["detail"]) == ("git", False, "git could not reach origin")


def test_ft_1_14_sync_pulls_new_commits(client: TestClient, tmp_path: Path) -> None:
    """FT-1.14 sync fast-forwards the workspace to origin's default branch; a second sync pulls nothing."""
    project = _add(client, tmp_path)
    _push_to_origin(tmp_path, project["git_url"], "main", {"NEW.md": "new\n"})
    r = client.post("/api/projects/shop/repos/shop/sync")
    assert r.status_code == 200
    assert r.json() == {"default_branch": "main", "pulled": 1}
    assert (Path(project["workspace"]) / "NEW.md").read_text() == "new\n"
    assert client.post("/api/projects/shop/repos/shop/sync").json() == {"default_branch": "main", "pulled": 0}


def test_ft_1_15_sync_refuses_dirty_workspace(client: TestClient, tmp_path: Path) -> None:
    """FT-1.15 sync is refused while tracked files have uncommitted changes, and leaves them as they are."""
    project = _add(client, tmp_path)
    readme = Path(project["workspace"]) / "README.md"
    readme.write_text("local edit\n")
    r = client.post("/api/projects/shop/repos/shop/sync")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "workspace_dirty"
    assert readme.read_text() == "local edit\n"


def test_ft_1_16_set_default_branch(client: TestClient, tmp_path: Path) -> None:
    """FT-1.16 the default branch changes to a branch origin has; the workspace checks it out."""
    project = _add(client, tmp_path)
    _push_to_origin(tmp_path, project["git_url"], "develop", {"DEV.md": "dev\n"})
    r = client.put("/api/projects/shop/repos/shop/default-branch", json={"branch": "develop"})
    assert r.status_code == 200
    assert r.json()["default_branch"] == "develop"
    assert client.get("/api/projects").json()[0]["default_branch"] == "develop"
    assert (Path(project["workspace"]) / "DEV.md").exists()


def test_ft_1_17_default_branch_validation(client: TestClient, tmp_path: Path) -> None:
    """FT-1.17 a branch origin lacks is 422 branch_not_found; a malformed name is 422 validation_error;
    an unknown project is 404."""
    _add(client, tmp_path)
    r = client.put("/api/projects/shop/repos/shop/default-branch", json={"branch": "nope"})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "branch_not_found")
    for bad in ["-x", "a..b", "", "a b"]:
        r = client.put("/api/projects/shop/repos/shop/default-branch", json={"branch": bad})
        assert (r.status_code, r.json()["error"]["code"]) == (422, "validation_error")
    r = client.put("/api/projects/ghost/repos/ghost/default-branch", json={"branch": "main"})
    assert (r.status_code, r.json()["error"]["code"]) == (404, "project_not_found")
    assert client.get("/api/projects").json()[0]["default_branch"] == "main"


def test_ft_1_18_remove_project(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    """FT-1.18 remove deletes the project, its runs and workspace; others stay; removing again is 404."""
    add_cart_project(client, tmp_path)
    _add(client, tmp_path, "blog")
    run = client.post("/api/projects/shop/runs", json={"agent": "plan", "ticket": "TKT-1"}).json()
    wait_run(client, run["id"])
    workspace = settings.workspaces_dir / "shop"
    assert workspace.exists()

    assert client.delete("/api/projects/shop").status_code == 204
    assert [p["name"] for p in client.get("/api/projects").json()] == ["blog"]
    assert client.get(f"/api/runs/{run['id']}").status_code == 404
    assert not workspace.exists()
    r = client.delete("/api/projects/shop")
    assert (r.status_code, r.json()["error"]["code"]) == (404, "project_not_found")


def test_ft_1_19_busy_project_refuses_changes(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """FT-1.19 while an agent runs on the project, sync, default branch and remove are 409 project_busy."""
    add_cart_project(client, tmp_path)

    def slow(_request: LlmRequest) -> LlmResponse:
        time.sleep(1.0)
        return final("planned")

    llm.responder = slow
    run = client.post("/api/projects/shop/runs", json={"agent": "plan", "ticket": "TKT-1"}).json()
    for method, path, body in [
        ("POST", "/api/projects/shop/repos/shop/sync", None),
        ("PUT", "/api/projects/shop/repos/shop/default-branch", {"branch": "main"}),
        ("DELETE", "/api/projects/shop", None),
    ]:
        r = client.request(method, path, json=body)
        assert (r.status_code, r.json()["error"]["code"]) == (409, "project_busy")
    wait_run(client, run["id"])
    assert client.post("/api/projects/shop/repos/shop/sync").status_code == 200


def test_ft_1_20_engine_settings_hide_tokens(client: TestClient) -> None:
    """FT-1.20 engine settings say which keys are set, never their values."""
    r = client.get("/api/engine-settings")
    assert r.status_code == 200
    body = r.json()
    assert body["anthropic_key_set"] is True
    assert "sk-canary-123" not in r.text
    assert body["max_active_tickets"] >= 1


def test_ft_1_29_commit_author(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FT-1.29 a repo's commit author: unset, then the user's git config, then the repo's own (Limo's commits
    carry it); empty name and email drop it again; half an author or a bad email is 422."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    project = _add(client, tmp_path)
    path = "/api/projects/shop/repos/shop/commit-author"
    assert client.get(path).json() == {"name": "", "email": "", "scope": "none"}

    (home / ".gitconfig").write_text("[user]\n\tname = Dev\n\temail = dev@corp.example\n")
    assert client.get(path).json() == {"name": "Dev", "email": "dev@corp.example", "scope": "user"}

    r = client.put(path, json={"name": " Sam Doe ", "email": "sam@corp.example"})
    assert r.json() == {"name": "Sam Doe", "email": "sam@corp.example", "scope": "repo"}
    workspace = Path(project["workspace"])
    (workspace / "notes").mkdir()
    (workspace / "notes" / "a.md").write_text("a\n")
    assert GitOps(LocalExecutor(), 60).commit_dir(workspace, "notes", "notes")
    log = subprocess.run(
        ["git", "log", "-1", "--format=%an <%ae>|%cn <%ce>"], cwd=workspace, capture_output=True, text=True
    )
    assert log.stdout.strip() == "Sam Doe <sam@corp.example>|Sam Doe <sam@corp.example>"

    assert client.put(path, json={"name": "", "email": ""}).json()["scope"] == "user"
    bad = ({"name": "Sam", "email": ""}, {"name": "Sam", "email": "nope"}, {"name": "", "email": "a@b"})
    for body in bad:
        assert client.put(path, json=body).status_code == 422
