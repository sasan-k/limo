"""Architecture page: three run buttons; context/ goes to the repo's open architecture branch (never straight
to the default branch), Create MR opens its review; docs and history come from that branch."""

import subprocess
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, wait_run, write_workspace_file
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

BASE = "/api/projects/shop/architecture"
BRANCH = "limo/architecture-1"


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


def _origin_log(tmp_path: Path, path: str = "context", branch: str = "main") -> list[str]:
    out = subprocess.run(
        ["git", "--git-dir", str(tmp_path / "shop.git"), "log", branch, "--format=%s", "--", path],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return out.splitlines()


def _origin_branches(tmp_path: Path) -> list[str]:
    out = subprocess.run(
        ["git", "--git-dir", str(tmp_path / "shop.git"), "branch", "--format=%(refname:short)"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return out.split()


def test_architecture_run_pushes_context_to_its_branch_never_the_default_one(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """A run's context/ changes are committed and pushed to limo/architecture-1; main and code stay as is."""
    add_cart_project(client, tmp_path)
    llm.script = _snapshot_script()
    run = _run(client)
    assert run["status"] == "succeeded", run["error"]
    assert run["agent"] == "architecture"
    assert llm.requests[0].messages[0]["content"] == "mode=init-existing"
    assert _origin_log(tmp_path) == []
    assert _origin_log(tmp_path, branch=BRANCH) == ["architecture: init-existing"]
    assert _origin_log(tmp_path, "src", BRANCH) == ["init"]
    overview = client.get(BASE).json()
    assert (overview["branch"], overview["base"]) == (BRANCH, "main")
    assert overview["blocked"] is None
    assert overview["unpushed"] == 0
    review = overview["review"]
    assert (review["branch"], review["pushed"], review["state"], review["mr_url"]) == (
        BRANCH,
        True,
        "open",
        None,
    )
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


def test_create_mr_opens_the_review_and_a_merge_starts_the_next_branch(
    client: TestClient, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    """Runs add to the open branch; Create MR opens one MR; once merged, main has the snapshot and the next
    run starts limo/architecture-2."""
    add_cart_project(client, tmp_path)
    r = client.post(f"{BASE}/mr")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "nothing_to_review"
    llm.script = _snapshot_script()
    _run(client)
    llm.script = [_write("context/code-rules.md", "# Code rules\n- max 60 lines\n", "tu_1"), final()]
    assert _run(client, "refresh")["status"] == "succeeded"
    assert _origin_log(tmp_path, branch=BRANCH) == ["architecture: refresh", "architecture: init-existing"]
    r = client.post(f"{BASE}/mr")
    assert r.status_code == 200, r.text
    assert r.json()["review"]["mr_url"] == "https://host.example/mr/1"
    assert client.post(f"{BASE}/mr").status_code == 200  # the open MR again, not a second one
    assert [(mr.branch, mr.base) for mr in host.mrs.values()] == [(BRANCH, "main")]
    host.merge(1)
    overview = client.get(BASE).json()
    assert (overview["branch"], overview["review"]) == ("main", None)
    assert [f["path"] for f in overview["files"]][:2] == ["context/INDEX.md", "context/code-rules.md"]
    llm.script = [_write("context/INDEX.md", "# Shop — Context Index v2\n", "tu_1"), final()]
    assert _run(client, "refresh")["status"] == "succeeded"
    assert _origin_log(tmp_path, branch="limo/architecture-2")[0] == "architecture: refresh"
    assert client.get(BASE).json()["review"]["branch"] == "limo/architecture-2"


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
    assert BRANCH not in _origin_branches(tmp_path)  # nothing written, nothing pushed
    assert client.get(BASE).json()["review"]["pushed"] is False
    assert client.post(f"{BASE}/mr").json()["error"]["code"] == "branch_not_pushed"


def test_uncommitted_workspace_changes_neither_block_nor_ship(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """The run works in its own worktree: changes left in the repo's workspace stay out of it."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "src/cart.py", "def total() -> int:\n    return 1\n")
    assert client.get(BASE).json()["blocked"] is None
    llm.script = _snapshot_script()
    assert _run(client)["status"] == "succeeded"
    assert _origin_log(tmp_path, "src", BRANCH) == ["init"]


def test_unpushed_context_commits_on_the_default_branch_move_to_the_branch(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """An older Limo committed context/ on the default branch and its push was refused (wrong author): the
    next run takes those commits to the architecture branch with the configured author; main goes back."""
    add_cart_project(client, tmp_path)
    workspace = settings.workspaces_dir / "shop"
    write_workspace_file(settings, "shop", "context/INDEX.md", "# Old snapshot\n")
    git = ["git", "-C", str(workspace)]
    subprocess.run([*git, "config", "--local", "user.name", "Dev"], check=True)
    subprocess.run([*git, "config", "--local", "user.email", "dev@example.com"], check=True)
    subprocess.run([*git, "add", "context"], check=True)
    old = ["-c", "user.name=Limo", "-c", "user.email=limo@localhost"]
    subprocess.run([*git, *old, "commit", "-qm", "architecture: init-existing"], check=True)
    llm.script = [final()]
    assert _run(client, "refresh")["status"] == "succeeded"
    ahead = subprocess.run([*git, "rev-list", "--count", "origin/main..main"], capture_output=True, text=True)
    assert ahead.stdout.strip() == "0"
    assert _origin_log(tmp_path) == []
    assert _origin_log(tmp_path, branch=BRANCH) == ["architecture: init-existing"]
    author = subprocess.run(
        ["git", "--git-dir", str(tmp_path / "shop.git"), "log", "-1", "--format=%ae", BRANCH],
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert author == "dev@example.com"


def _open_reviewed_branch(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    llm.script = _snapshot_script()
    _run(client)
    assert client.post(f"{BASE}/mr").status_code == 200


def test_review_feedback_round_trip_until_merged(
    client: TestClient, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    """MR comments show on the page; Apply feedback runs revise with them (plus typed feedback), pushes the
    fixes to the same branch and answers on the MR, asking the comments' authors (not the signed-in user)
    to review again and approve; handled comments stop showing; new ones show again."""
    _open_reviewed_branch(client, llm, tmp_path)
    host.comment(1, "code-rules.md: max 60 lines per function")
    host.comment(1, "and keep it short", author="dev")
    overview = client.get(BASE).json()
    assert [(n["id"], n["body"]) for n in overview["feedback"]] == [
        ("n1", "code-rules.md: max 60 lines per function"),
        ("n2", "and keep it short"),
    ]
    llm.script = [
        _write("context/code-rules.md", "# Code rules\n- max 60 lines per function\n", "tu_1"),
        final(
            "- MR comment n1: code-rules.md gets the 60-line rule\n- page: INDEX.md unchanged, already right"
        ),
    ]
    run = _run_revise(client, "Keep INDEX.md short")
    assert run["status"] == "succeeded", run["error"]
    task = llm.requests[-2].messages[0]["content"]
    assert task.startswith(
        "mode=revise\nreview feedback to apply:\n"
        "- [MR comment n1] code-rules.md: max 60 lines per function\n"
        "- [MR comment n2] and keep it short\n"
        "- [from the Architecture page] Keep INDEX.md short"
    )
    assert _origin_log(tmp_path, branch=BRANCH)[0] == "architecture: review fixes"
    reply = host.mrs[1].notes[-1].body
    assert reply.startswith("<!-- limo -->\nPushed review fixes to `limo/architecture-1`.")
    assert "code-rules.md gets the 60-line rule" in reply
    assert reply.endswith("@rev please review again and approve.")
    assert host.mrs[1].reviewers == ["rev"]
    assert client.get(BASE).json()["feedback"] == []
    host.comment(1, "stack.md: say Python 3.12")
    assert [n["id"] for n in client.get(BASE).json()["feedback"]] == ["n4"]
    host.merge(1)
    assert client.get(BASE).json()["feedback"] == []


def test_apply_feedback_needs_a_pushed_branch_and_some_feedback(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    r = client.post(f"{BASE}/runs", json={"mode": "revise", "feedback": "x"})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "nothing_to_revise")
    llm.script = _snapshot_script()
    _run(client)
    r = client.post(f"{BASE}/runs", json={"mode": "revise", "feedback": "   "})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "no_feedback")
    llm.script = [final("- page: not changed — nothing wrong")]
    assert _run_revise(client, "Check the stack")["status"] == "succeeded"
    assert _origin_log(tmp_path, branch=BRANCH) == ["architecture: init-existing"]  # no change, no commit


def test_long_review_feedback_still_starts_the_fix_run(
    client: TestClient, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    """Long MR comments plus typed feedback (well over 500 chars) start the run instead of a 500 error."""
    _open_reviewed_branch(client, llm, tmp_path)
    host.comment(1, "layout.md: " + "split per module. " * 60)
    llm.script = [final("- MR comment n1: not changed — already split")]
    run = _run_revise(client, "stack.md: " + "say Python 3.12. " * 200)
    assert run["status"] == "succeeded", run["error"]
    assert "[MR comment n1] layout.md: split per module." in llm.requests[-1].messages[0]["content"]


def _run_revise(client: TestClient, feedback: str) -> dict[str, Any]:
    r = client.post(f"{BASE}/runs", json={"mode": "revise", "feedback": feedback})
    assert r.status_code == 202, r.text
    return wait_run(client, r.json()["id"])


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
    assert "protected branch" in overview["review"]["error"]
    assert client.post(f"{BASE}/mr").json()["error"]["code"] == "branch_not_pushed"
    assert client.post(f"{BASE}/push").status_code == 502
    hook.unlink()
    r = client.post(f"{BASE}/push")
    assert r.status_code == 200
    assert r.json()["unpushed"] == 0
    assert r.json()["blocked"] is None
    assert r.json()["review"]["error"] is None
    assert _origin_log(tmp_path, branch=BRANCH) == ["architecture: init-existing"]
    assert _origin_log(tmp_path) == []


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


def test_typed_feedback_alone_still_asks_for_review_and_approval(
    client: TestClient, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    """With no MR comments to credit, the answer still asks for review and approval, naming no one."""
    _open_reviewed_branch(client, llm, tmp_path)
    llm.script = [final("- page: nothing to change")]
    assert _run_revise(client, "Is INDEX.md complete?")["status"] == "succeeded"
    reply = host.mrs[1].notes[-1].body
    assert reply.endswith(
        "No change was pushed.\n\n- page: nothing to change\n\nPlease review again and approve."
    )
    assert ("request_review", "") not in host.calls


def test_feedback_run_fixes_adrs_and_agent_docs_and_leaves_only_the_rest_to_the_human(
    client: TestClient, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    """A revise run reads and fixes this MR's ADRs and the repo's agent docs (never code); its `## MR
    changes` are set on the MR; its `## Needs you` items go to the page and the Inbox, not to the reviewer,
    until marked done."""
    _open_reviewed_branch(client, llm, tmp_path)
    host.comment(1, "ADR-1 says Go; AGENTS.md still says 40 lines; add a description and type::docs")
    llm.script = [
        tool_use("read_file", {"path": "context/adr/ADR-1.md"}, "tu_1"),
        _write("context/adr/ADR-1.md", "# ADR-1: Python engine\nstatus: accepted\nports: service\n", "tu_2"),
        _write("AGENTS.md", "# Agents\nRead context/INDEX.md first.\n", "tu_3"),
        _write("src/cart.py", "hacked\n", "tu_4"),
        final(
            "- MR comment n1: ADR-1 and AGENTS.md fixed\n\n"
            "## MR changes\nlabels: type::docs\nassignee: me\ndescription:\nContext snapshot.\n\nRefs #12\n\n"
            "## Needs you\n- Decide whether the Keto docs stay"
        ),
    ]
    assert _run_revise(client, "")["status"] == "succeeded"
    results = str(llm.requests[-1].messages)
    assert "read not allowed" not in results
    assert "write not allowed: src/cart.py" in results
    assert _origin_log(tmp_path, "AGENTS.md", BRANCH) == ["architecture: review fixes"]
    assert _origin_log(tmp_path, "context/adr", BRANCH)[0] == "architecture: review fixes"
    assert _origin_log(tmp_path, "src", BRANCH) == ["init"]
    mr = host.mrs[1]
    assert (mr.labels, mr.assignee, mr.description) == (
        ["type::docs"],
        "dev",
        "Context snapshot.\n\nRefs #12",
    )
    reply = mr.notes[-1].body
    assert "ADR-1 and AGENTS.md fixed" in reply
    assert "Keto" not in reply and "MR changes" not in reply
    todos = client.get(BASE).json()["todos"]
    assert [t["body"] for t in todos] == ["Decide whether the Keto docs stay"]
    item = next(i for i in client.get("/api/inbox").json() if i["kind"] == "todo")
    assert (item["reason"], item["repo"], item["subject"], item["link"]) == (
        "Decide whether the Keto docs stay",
        "shop",
        "architecture",
        mr_url(client),
    )
    assert client.post(f"/api/inbox/{item['id']}/continue", json={}).json()["reason"] == "done"
    assert client.get(BASE).json()["todos"] == []
    assert all(i["kind"] != "todo" for i in client.get("/api/inbox").json())


def test_mr_settings_the_host_refuses_become_a_todo(
    client: TestClient, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    _open_reviewed_branch(client, llm, tmp_path)
    host.fail_next.add("update_merge_request")
    llm.script = [final("- page: labels asked\n\n## MR changes\nlabels: type::docs")]
    assert _run_revise(client, "add type::docs")["status"] == "succeeded"
    todos = client.get(BASE).json()["todos"]
    assert [t["body"] for t in todos] == ["Set on the MR by hand (fake failure): labels type::docs"]


def mr_url(client: TestClient) -> str:
    return str(client.get(BASE).json()["review"]["mr_url"])


def test_repo_reviewers_from_settings_are_asked_with_the_commenters(
    client: TestClient, llm: FakeLlm, host: FakeHost, tmp_path: Path
) -> None:
    """Reviewers set for the repo in Settings are asked to review and approve too (first), plus whoever
    commented; logins are saved without `@`, once each."""
    _open_reviewed_branch(client, llm, tmp_path)
    path = "/api/projects/shop/repos/shop/reviewers"
    assert client.get(path).json() == {"reviewers": []}
    saved = client.put(path, json={"reviewers": ["@proxima", "rev", "proxima"]})
    assert saved.json() == {"reviewers": ["proxima", "rev"]}
    assert client.put(path, json={"reviewers": ["bad name"]}).status_code == 422
    host.comment(1, "stack.md: Python 3.12", author="ann")
    llm.script = [final("- MR comment n1: not changed — already 3.12")]
    assert _run_revise(client, "")["status"] == "succeeded"
    assert host.mrs[1].notes[-1].body.endswith("@proxima @rev @ann please review again and approve.")
    assert host.mrs[1].reviewers == ["proxima", "rev", "ann"]
