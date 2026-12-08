"""The engine owns the MR: its description (Problem, Solution, `Closes #N`) is rewritten on every push, the
reviewers are asked as soon as it is pushed (pipeline or not), and a failed pipeline or a conflict with the
default branch goes to a Build fix pass, which starts with that merge in progress."""

import sqlite3
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.hosts.ports import LIMO_MARK
from limo.hosts.repo import MergeRequestRepo
from limo.projects.repo import ProjectRepo
from tests.builders import add_cart_project, get_status, set_status, ticket_dir, wait_run
from tests.fakes.host import FakeHost, FakeMr
from tests.fakes.llm import FakeLlm, final, resolver_responder, tool_use

STEP = "/api/projects/shop/step"
POLL = "/api/projects/shop/poll"
NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)


def _built() -> list[object]:
    return [tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]}), final()]


def _ship(client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["proxima"]}).is_success
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        *_built(),
    ]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"


def _push_to_main(tmp_path: Path, files: dict[str, str]) -> None:
    """Another ticket merged: commit `files` on origin's main."""
    clone = tmp_path / f"other-{len(list(tmp_path.glob('other-*')))}"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "shop.git"), str(clone)], check=True)
    for rel, text in files.items():
        (clone / rel).write_text(text)
    git = ["git", "-C", str(clone), "-c", "user.name=x", "-c", "user.email=x@x"]
    subprocess.run([*git, "commit", "-qam", "other ticket"], check=True)
    subprocess.run([*git, "push", "-q", "origin", "main"], check=True)


@NO_VERIFY
def test_the_reviewers_are_asked_as_soon_as_the_mr_opens_without_waiting_for_its_pipeline(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    assert host.mrs[1].reviewers == ["proxima"]  # at once: no poll, no pipeline result yet
    ask = host.mrs[1].notes[-1].body
    assert ask.startswith(f"{LIMO_MARK}\n@proxima please review and approve. Check that")
    assert "no security issue" in ask and "no performance issue" in ask
    assert "changes no existing test of other behaviour" in ask
    assert "only where TKT-1's requirements directly require it" in ask
    for ci in ("running", "success"):
        host.mrs[1].ci = ci
        client.post(POLL)
    assert len(host.mrs[1].notes) == 1  # asked once


@NO_VERIFY
def test_an_mr_an_earlier_failed_ship_opened_still_asks_the_reviewers(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """A ship that opened the MR but failed before recording it: the next ship finds it, and the reviewers
    are still asked."""
    host.mrs[1] = FakeMr(branch="limo/TKT-1", base="main", title="TKT-1", git_url="")
    _ship(client, llm, settings, tmp_path)
    assert ("open_merge_request", "limo/TKT-1") not in host.calls
    assert host.mrs[1].reviewers == ["proxima"]


@NO_VERIFY
def test_a_failed_pipeline_goes_to_a_build_fix_pass(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    host.mrs[1].ci, host.mrs[1].ci_failed = "failed", ("unit — https://ci.example/1",)
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "planned"
    asked = len(host.mrs[1].notes)  # asked when the MR opened; not again on the red pipeline
    llm.script = _built()
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=1")
    assert "The pipeline failed on" in run["note"] and "unit — https://ci.example/1" in run["note"]
    assert len(host.mrs[1].notes) == asked


@NO_VERIFY
def test_the_description_closes_the_issue_and_is_rewritten_on_every_push(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    issue = next(n for n, i in host.issues.items() if i.title.startswith("TKT-1:"))
    mr = host.mrs[1]
    assert f"\n\nCloses #{issue}\n\n## Problem\n" in mr.description
    assert "## Review" in mr.description
    mr.description = ""  # e.g. an MR opened before descriptions were written
    host.request_changes(1, "rename total()", author="ann")
    client.post(POLL)
    llm.script = _built()
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    assert f"Closes #{issue}" in mr.description


@NO_VERIFY
def test_a_conflict_with_main_goes_to_a_fix_pass_that_resolves_the_merge(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    _push_to_main(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"})
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 3\n"}),
        *_built(),
    ]
    run = client.post(STEP).json()["run"]
    assert "Merge conflicts with origin/main in: src/cart.py" in run["note"]
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    bare = str(tmp_path / "shop.git")
    merged = subprocess.run(["git", "-C", bare, "merge-base", "--is-ancestor", "main", "limo/TKT-1"])
    assert merged.returncode == 0  # the branch now holds main: the MR merges cleanly
    assert client.post(POLL).json()["changes_requested"] == []


@NO_VERIFY
def test_conflict_markers_left_by_a_fix_pass_are_not_pushed(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    _push_to_main(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"})
    client.post(POLL)
    llm.script = _built()  # finishes without resolving the conflict
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert "<<<<<<< " in (ticket_dir(settings, "shop", "TKT-1") / "src/cart.py").read_text()
    assert client.post(STEP).json()["reason"] == "shipped"
    assert get_status(settings, "shop", "TKT-1") == "planned"  # back to Build, nothing pushed
    bare = str(tmp_path / "shop.git")
    behind = subprocess.run(["git", "-C", bare, "merge-base", "--is-ancestor", "main", "limo/TKT-1"])
    assert behind.returncode != 0


@NO_VERIFY
def test_an_approved_mr_whose_worktree_is_gone_still_gets_its_conflicts_fixed(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    host.approve(1)
    worktree = ticket_dir(settings, "shop", "TKT-1")
    workspace = str(settings.workspaces_dir / "shop")
    subprocess.run(["git", "-C", workspace, "worktree", "remove", "--force", str(worktree)], check=True)
    _push_to_main(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"})
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    llm.script = _built()
    run = client.post(STEP).json()["run"]
    assert "Merge conflicts with origin/main in: src/cart.py" in run["note"]


@NO_VERIFY
def test_feedback_typed_in_limo_carries_the_conflicts_the_engine_finds(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    _push_to_main(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"})
    llm.script = _built()
    r = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "fix the conflicts with main"})
    run = r.json()["run"]
    assert run["args"] == "review=1"
    assert "fix the conflicts with main" in run["note"]
    assert "Merge conflicts with origin/main in: src/cart.py" in run["note"]


def _fix(note: str) -> str:
    return '```json\n{"type": "fix", "note": "' + note + '", "why": "the human asked"}\n```'


@NO_VERIFY
def test_asking_the_resolver_sends_a_fix_pass_to_the_open_mr(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    set_status(settings, "shop", "TKT-1", "built")  # e.g. left in Verify by an escalation
    llm.responder = resolver_responder(
        settings.skills_dir, _fix("Resolve the conflicts the reviewer reported")
    )
    r = client.post(
        "/api/projects/shop/tickets/TKT-1/resolver", json={"text": "reviewer says conflicts, fix"}
    )
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert (run["agent"], run["ticket"]) == ("resolver", "TKT-1")
    wait_run(client, run["id"])
    bundle = (settings.workspaces_dir / "shop" / "work" / "incidents").glob("TKT-1-*.md")
    assert any("- human request: reviewer says conflicts, fix" in b.read_text() for b in bundle)
    assert client.post(STEP).json()["reason"] == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "planned"
    llm.responder = None
    llm.script = _built()
    fix = client.post(STEP).json()["run"]
    assert (fix["agent"], fix["args"]) == ("build", "review=1")
    assert "Resolve the conflicts the reviewer reported" in fix["note"]


@NO_VERIFY
def test_a_fix_with_no_open_mr_comes_back_to_you(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.responder = resolver_responder(settings.skills_dir, _fix("fix it"))
    run = client.post("/api/projects/shop/tickets/TKT-1/resolver", json={"text": "fix it"}).json()["run"]
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "needs_human"


def test_the_resolver_cannot_be_asked_about_a_finished_or_unknown_ticket(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "done")
    done = client.post("/api/projects/shop/tickets/TKT-1/resolver", json={"text": "x"})
    assert (done.status_code, done.json()["error"]["code"]) == (409, "ticket_finished")
    unknown = client.post("/api/projects/shop/tickets/TKT-99/resolver", json={"text": "x"})
    assert unknown.status_code == 404


@NO_VERIFY
def test_an_mr_still_waiting_to_ask_is_asked_on_the_next_check_while_its_pipeline_runs(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """An MR shipped while reviewers were asked only on a green pipeline: the next check asks them."""
    _ship(client, llm, settings, tmp_path)
    host.mrs[1].notes.clear()
    host.mrs[1].reviewers.clear()
    repo = MergeRequestRepo(settings.db_path)
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    mr = repo.open_for_ticket(project.id, "TKT-1")
    assert mr is not None
    repo.set_ask_pending(mr.id, "new")
    repo.set_asked(mr.id, "")  # such an MR was never asked
    host.mrs[1].ci = "running"
    client.post(POLL)
    assert host.mrs[1].reviewers == ["proxima"]


@NO_VERIFY
def test_a_new_mr_follows_the_repo_rules_title_assignee_labels_and_issue(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """Title `type(scope): title` from the plan's `change:` line, assigned to the signed-in user, the repo's
    labels (Settings), and the GitLab/GitHub issue it closes in the description."""
    add_cart_project(client, tmp_path)
    labels = {"labels": ["team::authz", "limo", "  ", "limo"]}
    assert client.put("/api/projects/shop/repos/shop/labels", json=labels).json() == {
        "labels": ["team::authz", "limo"]
    }
    plan = Path(client.get("/api/projects/shop/repos").json()[0]["workspace"]) / "work/plans/TKT-1.md"
    plan.write_text("---\nticket: TKT-1\nchange: fix(cart)\n---\n" + plan.read_text())
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        *_built(),
    ]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    mr = host.mrs[1]
    assert mr.title == "fix(cart): Cart shows a total"
    assert mr.assignee == "dev"
    assert mr.labels == ["team::authz", "limo"]
    issue = next(n for n, i in host.issues.items() if i.title.startswith("TKT-1:"))
    assert f"Closes #{issue}" in mr.description
    log = subprocess.run(
        ["git", "log", "-1", "--format=%s", "limo/TKT-1"],
        cwd=tmp_path / "shop.git",
        capture_output=True,
        text=True,
    )
    assert log.stdout.strip() == "fix(cart): Cart shows a total"


@NO_VERIFY
def test_without_a_change_line_the_title_is_a_feat_scoped_to_the_repo(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    assert host.mrs[1].title == "feat(shop): Cart shows a total"
    assert host.mrs[1].labels == []  # none set for the repo


def test_labels_must_be_one_line_without_commas(client: TestClient, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    assert client.get("/api/projects/shop/repos/shop/labels").json() == {"labels": []}
    for bad in ("a,b", "a\nb", "x" * 101):
        assert client.put("/api/projects/shop/repos/shop/labels", json={"labels": [bad]}).status_code == 422


@NO_VERIFY
def test_an_mr_opened_before_the_rules_gets_them_on_its_next_check_once(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path)
    mr = host.mrs[1]
    mr.title, mr.assignee, mr.labels = "TKT-1: Cart shows a total", None, []  # as opened before the rules
    conn = sqlite3.connect(settings.db_path)
    conn.execute("UPDATE merge_requests SET ruled = 0")
    conn.commit()
    conn.close()
    assert client.put("/api/projects/shop/repos/shop/labels", json={"labels": ["limo"]}).is_success
    client.post(POLL)
    assert (mr.title, mr.assignee, mr.labels) == ("feat(shop): Cart shows a total", "dev", ["limo"])
    mr.assignee = "ann"  # handed over on the host
    client.post(POLL)
    assert mr.assignee == "ann"  # applied once only


@NO_VERIFY
def test_a_ticket_under_an_imported_issue_says_part_of_it(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    parent = host.add_issue("Cart", "The cart needs work.")
    source = (
        f"---\nid: RQ-1\nsource: https://host.example/issues/{parent}\nsource_issue: {parent}\n---\n# Cart\n"
    )
    add_cart_project(client, tmp_path, extra={"work/requirements/RQ-1/request.md": source})
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        *_built(),
    ]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"

    issue = next(n for n, i in host.issues.items() if i.title.startswith("TKT-1:"))
    assert issue in host.issues[parent].children
    assert f"\n\nCloses #{issue}\nPart of #{parent}\n\n## Problem\n" in host.mrs[1].description
