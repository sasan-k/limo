import json
import os
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.fakes.llm import FakeLlm, stage_responder

CART_FEATURE = """Feature: Cart

  @SC-1 @REQ-1
  Scenario: Cart shows a total
    Given a cart

  @SC-2 @REQ-2
  Scenario: Cart total includes tax
    Given a cart

  @SC-3 @REQ-3
  Scenario: Cart can be emptied
    Given a cart
"""
CART_REQS = "# RQ-1 — Cart\n- REQ-1 [F] total\n- REQ-2 [F] tax\n- REQ-3 [F] empty\n"
CART_PLAN = "# TKT-1\n\n## Context pack\n- `src/cart.py` — cart logic\n\n## Steps\n"
CART_MAP = """requirement: RQ-1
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
"""


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def make_git_repo(root: Path, name: str, files: dict[str, str]) -> str:
    """Create bare repo <root>/<name>.git whose branch main holds `files`; return its file:// URL."""
    src = root / f"{name}-src"
    src.mkdir(parents=True)
    for rel, text in files.items():
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(text)
    _git("init", "-b", "main", cwd=src)
    _git("add", ".", cwd=src)
    _git("-c", "user.name=limo", "-c", "user.email=limo@example.com", "commit", "-m", "init", cwd=src)
    bare = root / f"{name}.git"
    _git("clone", "--bare", str(src), str(bare), cwd=root)
    return bare.as_uri()


def make_empty_bare_repo(root: Path, name: str) -> str:
    """Create an empty bare repo <root>/<name>.git (no commits); return its file:// URL."""
    bare = root / f"{name}.git"
    _git("init", "--bare", str(bare), cwd=root)
    return bare.as_uri()


def make_skills_repo(root: Path) -> Path:
    """Copy the real skills/ into a new git repo <root>/app with one commit; return <root>/app/skills."""
    app = root / "app"
    shutil.copytree(Settings(_env_file=None).skills_dir, app / "skills")
    _git("init", "-b", "main", cwd=app)
    _git("add", ".", cwd=app)
    _git("-c", "user.name=limo", "-c", "user.email=limo@example.com", "commit", "-m", "init", cwd=app)
    return app / "skills"


CART_TICKETS = ("TKT-1", "TKT-2", "TKT-3")


def add_cart_project(
    client: TestClient,
    root: Path,
    name: str = "shop",
    extra: dict[str, str] | None = None,
    queue: bool = True,
) -> None:
    """Add project `name` whose repo has src/cart.py, src/payment.py, CLAUDE.md, the feature cart map, the
    TKT-1 and TKT-3 plans, and any `extra` files. With `queue`, TKT-1..3 are queued so the runner plans
    them."""
    url = make_git_repo(
        root,
        name,
        {
            **(extra or {}),
            "src/cart.py": "def total() -> int:\n    return 0\n",
            "src/payment.py": "SECRET = 1\n",
            "CLAUDE.md": "secret house rules\n",
            "work/requirements/RQ-1/map.yaml": CART_MAP,
            "work/requirements/RQ-1/reqs.md": CART_REQS,
            "work/requirements/RQ-1/scenarios/cart.feature": CART_FEATURE,
            "work/plans/TKT-1.md": CART_PLAN,
            "work/plans/TKT-3.md": CART_PLAN,
        },
    )
    r = client.post("/api/projects", json={"name": name, "git_url": url, "host": "github"})
    assert r.status_code == 201
    if queue:
        for ticket in CART_TICKETS:
            assert client.put(f"/api/projects/{name}/board/queue/{ticket}").status_code == 200


def fx_env(settings: Settings, project: str) -> dict[str, str]:
    env = dict(os.environ)
    env["PATH"] = f"{settings.scripts_dir}{os.pathsep}{env.get('PATH', '')}"
    env["FX_DB"] = str(settings.db_path)
    env["FX_SCOPE"] = project
    return env


def set_status(settings: Settings, project: str, ticket: str, status: str, *extra: str) -> None:
    subprocess.run(
        ["fx", "set", "work", ticket, f"status={status}", *extra],
        cwd=settings.workspaces_dir / project,
        env=fx_env(settings, project),
        check=True,
        capture_output=True,
    )


def get_status(settings: Settings, project: str, ticket: str) -> str:
    out = subprocess.run(
        ["fx", "status", "work", ticket],
        cwd=settings.workspaces_dir / project,
        env=fx_env(settings, project),
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return out.split("status=", 1)[1].split()[0]


def ticket_dir(settings: Settings, project: str, ticket: str) -> Path:
    """The ticket's own worktree."""
    return settings.tickets_dir / project / ticket


def write_ticket_file(settings: Settings, project: str, ticket: str, rel: str, text: str) -> None:
    path = ticket_dir(settings, project, ticket) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def write_workspace_file(settings: Settings, project: str, rel: str, text: str) -> None:
    path = settings.workspaces_dir / project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def wait_run(client: TestClient, run_id: str, limit_s: float = 5) -> dict[str, Any]:
    """Poll GET /api/runs/{id} until it is succeeded or failed (`limit_s` at most)."""
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] in ("succeeded", "failed"):
            return run
        time.sleep(0.02)
    raise AssertionError(f"run {run_id} did not finish")


def start_and_wait(
    client: TestClient, agent: str, ticket: str | None = "TKT-1", project: str = "shop"
) -> dict[str, Any]:
    """POST a run and wait for it to finish (see wait_run)."""
    body = {"agent": agent, "ticket": ticket}
    r = client.post(f"/api/projects/{project}/runs", json=body)
    assert r.status_code == 202
    return wait_run(client, r.json()["id"])


def next_event(lines: Iterator[str], event_type: str, timeout_s: float = 5.0) -> dict[str, Any]:
    """Read SSE lines until an event of `event_type`; return its parsed data envelope.
    Needs a heartbeat shorter than `timeout_s` so the loop wakes up."""
    deadline = time.monotonic() + timeout_s
    current: str | None = None
    for line in lines:
        if time.monotonic() > deadline:
            break
        if line.startswith("event: "):
            current = line.removeprefix("event: ")
        elif line.startswith("data: ") and current == event_type:
            return dict(json.loads(line.removeprefix("data: ")))
    raise AssertionError(f"no {event_type} event within {timeout_s} s")


def drive_to_review(client: TestClient, llm: FakeLlm, settings: Settings, project: str = "shop") -> None:
    """Run plan/build/verify/close for TKT-1 through POST step until its status is review (max 8 steps)."""
    llm.responder = stage_responder(settings.skills_dir)
    for _ in range(8):
        if get_status(settings, project, "TKT-1") == "review":
            return
        r = client.post(f"/api/projects/{project}/step")
        assert r.status_code == 200
        run = r.json()["run"]
        if run is not None:
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                state = client.get(f"/api/runs/{run['id']}").json()["status"]
                if state in ("succeeded", "failed"):
                    break
                time.sleep(0.02)
    raise AssertionError("TKT-1 did not reach review")


def set_auto_merge(client: TestClient, repo: str = "shop", on: bool = True, project: str = "shop") -> None:
    """Settings › repo: open the repo's MRs with auto-merge on (off unless set)."""
    r = client.put(f"/api/projects/{project}/repos/{repo}/auto-merge", json={"auto_merge": on})
    assert r.status_code == 200, r.text
