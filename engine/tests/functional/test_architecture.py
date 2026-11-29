"""Architecture page: three run buttons, context/ pushed straight to the default branch, docs and history."""

import subprocess
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, wait_run, write_workspace_file
from tests.fakes.llm import FakeLlm, final, tool_use

BASE = "/api/projects/shop/architecture"


def _write(path: str, content: str, tool_id: str) -> Any:
    return tool_use("write_file", {"path": path, "content": content}, tool_id)


def _snapshot_script() -> list[Any]:
    return [
        _write("context/INDEX.md", "# Shop — Context Index\n", "tu_1"),
        _write("context/code-rules.md", "# Code rules\n", "tu_2"),
        _write("context/adr/ADR-1.md", "# ADR-1: Python engine\nstatus: accepted\n", "tu_3"),
        _write("context/adr/ADR-2.md", "# ADR-2: SQLite\nstatus: superseded by ADR-3\n", "tu_4"),
        _write("src/cart.py", "hacked\n", "tu_5"),
        tool_use("read_file", {"path": "context/adr/ADR-1.md"}, "tu_6"),
        final(),
    ]


def _run(client: TestClient, mode: str = "init-existing", stack: str | None = None) -> dict[str, Any]:
    r = client.post(f"{BASE}/runs", json={"mode": mode, "stack": stack})
    assert r.status_code == 202, r.text
    return wait_run(client, r.json()["id"])


def _origin_log(tmp_path: Path, path: str = "context") -> list[str]:
    out = subprocess.run(
        ["git", "--git-dir", str(tmp_path / "shop.git"), "log", "main", "--format=%s", "--", path],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return out.splitlines()


def test_architecture_run_pushes_context_to_the_default_branch(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """A run's context/ changes are committed and pushed to main with no approval; nothing else ships."""
    add_cart_project(client, tmp_path)
    llm.script = _snapshot_script()
    run = _run(client)
    assert run["status"] == "succeeded", run["error"]
    assert run["agent"] == "architecture"
    assert llm.requests[0].messages[0]["content"] == "mode=init-existing"
    assert _origin_log(tmp_path) == ["architecture: init-existing"]
    assert _origin_log(tmp_path, "src") == ["init"]
    overview = client.get(BASE).json()
    assert overview["blocked"] is None
    assert overview["unpushed"] == 0
    files = [(f["path"], f["group"], f["status"]) for f in overview["files"]]
    assert files == [
        ("context/INDEX.md", "snapshot", None),
        ("context/code-rules.md", "rules", None),
        ("context/adr/ADR-1.md", "decisions", "accepted"),
        ("context/adr/ADR-2.md", "decisions", "superseded"),
    ]
    calls = overview["runs"][0]["calls"]
    rejected = [c["target"] for c in calls if c["status"] == "rejected"]
    assert rejected == ["src/cart.py", "context/adr/ADR-1.md"]  # writes ADR records, never reads them


def test_context_file_history_and_diff_come_from_git(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    llm.script = _snapshot_script()
    _run(client)
    llm.script = [_write("context/code-rules.md", "# Code rules\n- max 60 lines\n", "tu_1"), final()]
    assert _run(client, "refresh")["status"] == "succeeded"
    doc = client.get(f"{BASE}/file", params={"path": "context/code-rules.md"}).json()
    assert doc["content"] == "# Code rules\n- max 60 lines\n"
    history = client.get(f"{BASE}/history", params={"path": "context/code-rules.md"}).json()
    assert [v["message"] for v in history] == ["architecture: refresh", "architecture: init-existing"]
    diff = client.get(
        f"{BASE}/diff", params={"path": "context/code-rules.md", "version": history[0]["version"]}
    ).json()
    assert "+- max 60 lines" in diff["diff"]


def test_run_starts_with_the_snapshot_preloaded_but_never_adrs(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """Like spec, the snapshot already in context/ goes into the prompt and shows as preloads; ADRs never."""
    add_cart_project(client, tmp_path)
    llm.script = _snapshot_script()
    _run(client)
    llm.script = [final()]
    run = _run(client, "refresh")
    assert run["status"] == "succeeded", run["error"]
    task = llm.requests[-1].messages[0]["content"]
    assert task.startswith("mode=refresh")
    assert '<file path="context/code-rules.md">\n# Code rules\n</file>' in task
    assert "ADR-" not in task
    calls = client.get(BASE).json()["runs"][0]["calls"]
    assert [c["target"] for c in calls if c["name"] == "preload"] == [
        "context/INDEX.md",
        "context/code-rules.md",
    ]


def test_init_new_passes_the_chosen_stack(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    llm.script = [final()]
    run = _run(client, "init-new", "  Go + Postgres  ")
    assert run["status"] == "succeeded", run["error"]
    assert llm.requests[0].messages[0]["content"] == "mode=init-new\nchosen stack: Go + Postgres"
    assert _origin_log(tmp_path) == []  # nothing written, nothing committed


def test_run_is_refused_while_ticket_work_is_uncommitted(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "src/cart.py", "def total() -> int:\n    return 1\n")
    blocked = client.get(BASE).json()["blocked"]
    assert blocked.startswith("ticket work in progress")
    r = client.post(f"{BASE}/runs", json={"mode": "refresh"})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "architecture_blocked"
    assert llm.requests == []


def test_failed_push_keeps_the_commit_and_push_again_sends_it(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    hook = tmp_path / "shop.git" / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho protected branch >&2\nexit 1\n")
    hook.chmod(0o755)
    llm.script = _snapshot_script()
    run = _run(client)
    assert run["status"] == "failed"
    assert run["error"].startswith("push failed")
    overview = client.get(BASE).json()
    assert overview["unpushed"] == 1
    assert overview["blocked"] == "context changes are not pushed yet; push them first"
    assert client.post(f"{BASE}/push").status_code == 502
    hook.unlink()
    r = client.post(f"{BASE}/push")
    assert r.status_code == 200
    assert r.json()["unpushed"] == 0
    assert r.json()["blocked"] is None
    assert _origin_log(tmp_path) == ["architecture: init-existing"]


def test_invalid_architecture_requests_are_rejected(client: TestClient, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    for body in (
        {"mode": "rewrite"},
        {},
        {"mode": "refresh", "stack": "x" * 501},
        {"mode": "refresh", "x": 1},
    ):
        assert client.post(f"{BASE}/runs", json=body).status_code == 422, body
    for path in ("src/cart.py", "context/../src/cart.py", "context/a.txt"):
        assert client.get(f"{BASE}/file", params={"path": path}).status_code == 422, path
    params = {"path": "context/INDEX.md", "version": "HEAD~1"}
    assert client.get(f"{BASE}/diff", params=params).status_code == 422
    r = client.get(f"{BASE}/file", params={"path": "context/missing.md"})
    assert r.status_code == 404
    assert client.get("/api/projects/nope/architecture").status_code == 404
