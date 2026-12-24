"""Without the Verify stage (the default): Build applies the doc updates, the MR opens straight after, review
comments go back to Build as a fix pass on the same branch, the reviewers are asked again, and one ticket runs
at a time until its MR merges."""

import subprocess
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.agents.context_pack import doc_files
from limo.config import Settings
from limo.hosts.ports import LIMO_MARK
from limo.llm.ports import LlmRequest, LlmResponse
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

STEP = "/api/projects/shop/step"
POLL = "/api/projects/shop/poll"
NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)


def _built(status: str = "built") -> list[object]:
    return [tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", f"status={status}"]}), final()]


def _rename() -> object:
    """A fix pass's code change."""
    return tool_use(
        "write_file", {"path": "src/cart.py", "content": "def cart_total() -> int:\n    return 0\n"}
    )


def _build_and_ship(client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = _built()
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["ticket"], run["args"]) == ("build", "TKT-1", None)
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "shipped"


@NO_VERIFY
def test_a_built_ticket_opens_its_mr_with_no_verify_or_close_run(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert host.mrs[1].branch == "limo/TKT-1"
    agents = [r["agent"] for r in client.get("/api/agent-runs").json()]
    assert "verify" not in agents and "close" not in agents


@NO_VERIFY
def test_a_ready_ticket_builds_while_another_ticket_is_in_review(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """TKT-1's MR is still open: planned TKT-3 (no dependencies) builds on its own, no human step."""
    _build_and_ship(client, llm, settings, tmp_path)
    set_status(settings, "shop", "TKT-3", "planned")
    llm.script = [final()]
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["ticket"]) == ("build", "TKT-3")
    assert get_status(settings, "shop", "TKT-1") == "review"


@NO_VERIFY
def test_review_comments_go_to_a_build_fix_pass_and_the_reviewers_are_asked_again(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["proxima"]}).is_success
    host.request_changes(1, "rename total() to cart_total()", author="ann")
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "planned"
    report = "work/reports/TKT-1-build-review-1.md"
    llm.script = [
        tool_use(
            "write_file", {"path": "src/cart.py", "content": "def cart_total() -> int:\n    return 0\n"}
        ),
        tool_use("write_file", {"path": report, "content": "- rename: done, total() is cart_total()\n"}),
        *_built(),
    ]
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=1")
    assert "- @ann: rename total() to cart_total()" in run["note"]
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert client.post(POLL).json()["changes_requested"] == []  # no pipeline: the reviewers are asked now
    assert host.mrs[1].reviewers == ["proxima"]  # the reviewer set in Settings, not the other commenter
    reply = host.mrs[1].notes[-1].body
    assert reply.startswith(LIMO_MARK)
    assert "- rename: done, total() is cart_total()" in reply  # each item's answer, on the MR
    assert "\n@proxima please review again." in reply
    assert "Check these items only." in reply and reply.rstrip().endswith("please review and approve.")
    assert "@ann" not in reply
    assert "limo" not in reply.lower()
    assert client.post(POLL).json()["changes_requested"] == []  # Limo's own reply is not a review


@NO_VERIFY
def test_comments_while_a_fix_is_due_join_it(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """A second comment before the fix pass ran: the next fix pass answers both."""
    _build_and_ship(client, llm, settings, tmp_path)
    host.request_changes(1, "first", author="ann")
    client.post(POLL)
    host.request_changes(1, "second", author="bob")
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    llm.script = _built()
    run = client.post(STEP).json()["run"]
    assert run["args"] == "review=2"
    assert "- @ann: first" in run["note"] and "- @bob: second" in run["note"]


@NO_VERIFY
def test_a_comment_on_a_ticket_out_of_review_still_goes_to_build(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """The ticket sits in Verify (built) or Build with its MR open, e.g. after an escalation: a reviewer's
    comment is read, not reported as 'no new comments'."""
    _build_and_ship(client, llm, settings, tmp_path)
    set_status(settings, "shop", "TKT-1", "built")
    host.request_changes(1, "there are conflicting files", author="rev")
    result = client.post(POLL).json()
    assert result["changes_requested"] == ["TKT-1"] and result["commented"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "planned"


def test_doc_updates_name_the_context_files_build_edits() -> None:
    plan = (
        "## Steps\n- file: `src/a.py`\n## Doc updates\n- context/api.md: add GET /x\n"
        "- context/glossary.md: none\n- `context/data.md`: new table\n- adr: none\n## Fix 1\n"
    )
    assert doc_files(plan) == {"context/api.md", "context/data.md"}


@NO_VERIFY
def test_a_fix_pass_that_stops_is_stuck_like_any_build(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    host.request_changes(1, "rename total()", author="ann")
    client.post(POLL)
    llm.script = [final()]  # the fix pass ends without moving the ticket on
    run = client.post(STEP).json()["run"]
    assert run["args"] == "review=1"
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "resolving"  # not a second fix pass


@NO_VERIFY
def test_a_new_mr_says_what_it_changes_and_asks_the_reviewers(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["proxima"]}).is_success
    set_status(settings, "shop", "TKT-1", "planned")
    report = "work/reports/TKT-1-build-r1-1.md"
    llm.script = [
        tool_use("write_file", {"path": report, "content": "## Files changed\n- `src/cart.py` (edited)\n"}),
        *_built(),
    ]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    mr = host.mrs[1]
    assert mr.description.startswith("**TKT-1: Cart shows a total**")
    assert "## Problem" in mr.description
    assert "`src/cart.py` (edited)" in mr.description
    assert "## Review" in mr.description
    assert mr.reviewers == ["proxima"]
    assert mr.notes[-1].body.startswith(f"{LIMO_MARK}\n@proxima please review and approve. Check that")


@NO_VERIFY
def test_feedback_typed_in_limo_goes_to_a_build_fix_pass_on_the_same_mr(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    llm.script = _built()
    r = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "Use Decimal for money"})
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=1")
    assert "Use Decimal for money" in run["note"]
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    client.post(POLL)
    assert host.mrs[1].notes[-1].body == (  # only the ask and its checks: short
        f"{LIMO_MARK}\nPlease review and approve. Check that this change:\n"
        "- introduces no security issue;\n"
        "- introduces no performance issue;\n"
        "- changes no existing test of other behaviour, and a functional or spec test only where TKT-1's"
        " requirements directly require it;\n"
        "- has functional tests for every scenario, edge case and production failure of TKT-1: list each"
        " gap.\n"
        "Request changes otherwise."
    )
    again = client.post("/api/projects/shop/tickets/TKT-3/review", json={"text": "x"})
    assert (again.status_code, again.json()["error"]["code"]) == (409, "no_open_mr")


@NO_VERIFY
def test_feedback_after_a_stopped_fix_pass_starts_a_new_one(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """The ticket is back in Build (planned) with its MR open: typed feedback still goes to a fix pass."""
    _build_and_ship(client, llm, settings, tmp_path)
    llm.script = [final()]  # the fix pass stops: the ticket stays planned
    r = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "first"})
    wait_run(client, r.json()["run"]["id"])
    assert get_status(settings, "shop", "TKT-1") == "planned"
    llm.script = _built()
    again = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "fix the conflicts"})
    assert again.status_code == 200, again.text
    run = again.json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=2")  # not a stuck incident
    assert "fix the conflicts" in run["note"]


@NO_VERIFY
def test_with_no_reviewers_set_the_commenters_are_asked_again(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """No reviewers in Settings: after the fix pass, whoever commented is asked to review again."""
    _build_and_ship(client, llm, settings, tmp_path)
    host.request_changes(1, "rename total()", author="ann")
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    llm.script = [_rename(), *_built()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    client.post(POLL)
    assert host.mrs[1].reviewers == ["ann"]
    assert "\n@ann please review again." in host.mrs[1].notes[-1].body


@NO_VERIFY
def test_a_comment_edited_after_its_fix_pass_goes_to_a_new_one(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """A reviewer posts a placeholder, then replaces it with its findings: the findings are new comments."""
    _build_and_ship(client, llm, settings, tmp_path)
    host.request_changes(
        1,
        "🔍 On it, @me — investigating now. I'll replace this comment with my findings, and approve if"
        " they're clean in a few minutes.",
        author="proxima",
    )
    assert client.post(POLL).json()["changes_requested"] == []  # the placeholder: nothing to fix yet
    host.edit_comment(1, "c1", "total() is O(n^2): sum once")
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=1")
    assert "- @proxima: total() is O(n^2): sum once" in run["note"]
    assert "investigating" not in run["note"]


@NO_VERIFY
def test_feedback_closes_the_tickets_escalation(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    llm.script = [final()]
    r = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "first"})
    wait_run(client, r.json()["run"]["id"])
    llm.script = [final()]  # the resolver gives no action: the ticket escalates
    resolving = client.post(STEP).json()
    assert resolving["reason"] == "resolving"
    wait_run(client, resolving["run"]["id"])
    client.post(STEP)
    assert [i for i in client.get("/api/inbox").json() if i["ticket"] == "TKT-1"]
    llm.script = _built()
    run = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "fix it"}).json()["run"]
    assert run["args"] == "review=2"
    assert not [i for i in client.get("/api/inbox").json() if i["ticket"] == "TKT-1"]


@NO_VERIFY
def test_feedback_typed_while_a_run_is_under_way_is_held_and_sent_once_it_ends(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """Send to Build while the ticket's fix pass runs: held (reason queued), then the first step after the run
    starts a fix pass with it, the unpushed asks of the stopped pass carried along."""
    _build_and_ship(client, llm, settings, tmp_path)
    release = threading.Event()

    def respond(request: LlmRequest) -> LlmResponse:
        release.wait(5)
        return final()  # the fix pass stops: the ticket stays planned, its fix still due

    llm.responder = respond
    url = "/api/projects/shop/tickets/TKT-1/review"
    first = client.post(url, json={"text": "first"}).json()["run"]
    try:
        held = client.post(url, json={"text": "raise coverage in src/cart.py"})
        assert held.status_code == 200, held.text
        assert held.json() == {"run": None, "reason": "queued"}
        assert client.get(url).json() == ["raise coverage in src/cart.py"]
    finally:
        release.set()
    wait_run(client, first["id"])
    llm.responder = None
    llm.script = _built()
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=2")
    assert "raise coverage in src/cart.py" in run["note"] and "first" in run["note"]
    assert client.get(url).json() == []


def _push_to_mr_branch(tmp_path: Path, files: dict[str, str], branch: str = "limo/TKT-1") -> None:
    """Someone else commits to the ticket's MR branch on the host (a reviewer's suggestion, a host rebase)."""
    other = tmp_path / f"reviewer-clone-{branch.replace('/', '-')}"
    if not other.exists():
        subprocess.run(
            ["git", "clone", "-q", "-b", branch, str(tmp_path / "shop.git"), str(other)], check=True
        )
    for rel, text in files.items():
        (other / rel).write_text(text)
    git = ["git", "-c", "user.name=ann", "-c", "user.email=ann@example.com"]
    subprocess.run([*git, "commit", "-qam", "suggestion"], cwd=other, check=True)
    subprocess.run(["git", "push", "-q", "origin", branch], cwd=other, check=True)


def _remote_file(tmp_path: Path, rel: str) -> str:
    shown = subprocess.run(
        ["git", "show", f"limo/TKT-1:{rel}"], cwd=tmp_path / "shop.git", capture_output=True, text=True
    )
    return shown.stdout


@NO_VERIFY
def test_commits_pushed_to_the_mr_branch_by_others_are_merged_not_rejected(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    _push_to_mr_branch(tmp_path, {"CLAUDE.md": "house rules, edited by a reviewer\n"})
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        *_built(),
    ]
    r = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "return 1"})
    wait_run(client, r.json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    assert _remote_file(tmp_path, "CLAUDE.md") == "house rules, edited by a reviewer\n"
    assert "return 1" in _remote_file(tmp_path, "src/cart.py")


@NO_VERIFY
def test_conflicting_commits_on_the_mr_branch_send_the_ticket_to_build_instead_of_failing(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        *_built(),
    ]
    r = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "return 1"})
    wait_run(client, r.json()["run"]["id"])
    _push_to_mr_branch(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"})  # while it built
    assert client.post(STEP).json()["reason"] == "shipped"  # handled: no git_failed
    assert get_status(settings, "shop", "TKT-1") == "planned"
    assert "return 2" in _remote_file(tmp_path, "src/cart.py")  # nothing forced over the other commit
    reviews = sorted((tmp_path).rglob("work/reports/TKT-1-review-*.md"))
    assert "origin/limo/TKT-1 has commits" in reviews[-1].read_text()


@NO_VERIFY
def test_mr_branch_commits_are_merged_in_a_clone_that_fetches_only_its_default_branch(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """A single-branch clone (or a remote added by hand): a plain fetch leaves origin/limo/TKT-1 stale."""
    _build_and_ship(client, llm, settings, tmp_path)
    clone = client.get("/api/projects/shop/repos").json()[0]["workspace"]
    narrow = "+refs/heads/main:refs/remotes/origin/main"
    subprocess.run(["git", "config", "remote.origin.fetch", narrow], cwd=clone, check=True)
    subprocess.run(["git", "update-ref", "-d", "refs/remotes/origin/limo/TKT-1"], cwd=clone, check=True)
    _push_to_mr_branch(tmp_path, {"CLAUDE.md": "house rules, edited by a reviewer\n"})
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        *_built(),
    ]
    r = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "return 1"})
    wait_run(client, r.json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    assert _remote_file(tmp_path, "CLAUDE.md") == "house rules, edited by a reviewer\n"
    assert "return 1" in _remote_file(tmp_path, "src/cart.py")


@NO_VERIFY
def test_a_merge_left_open_with_nothing_to_change_is_concluded_before_the_push(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """A conflict resolved to the branch's side leaves MERGE_HEAD with no staged change: it must still be
    committed, or every later merge is skipped and the push is rejected (non-fast-forward)."""
    _build_and_ship(client, llm, settings, tmp_path)
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        *_built(),
    ]
    r = client.post("/api/projects/shop/tickets/TKT-1/review", json={"text": "return 1"})
    wait_run(client, r.json()["run"]["id"])
    tree = settings.tickets_dir / "shop" / "TKT-1"
    git = ["git", "-c", "user.name=ann", "-c", "user.email=ann@example.com"]
    subprocess.run([*git, "commit", "-qam", "fix"], cwd=tree, check=True)
    _push_to_mr_branch(tmp_path, {"src/cart.py": "def total() -> int:\n    return 2\n"}, "main")
    subprocess.run(["git", "fetch", "-q", "origin"], cwd=tree, check=True)
    subprocess.run([*git, "merge", "origin/main"], cwd=tree, capture_output=True)
    subprocess.run(["git", "checkout", "--ours", "src/cart.py"], cwd=tree, check=True)
    subprocess.run(["git", "add", "src/cart.py"], cwd=tree, check=True)  # resolved as HEAD, still merging
    _push_to_mr_branch(tmp_path, {"CLAUDE.md": "house rules, edited by a reviewer\n"})
    assert client.post(STEP).json()["reason"] == "shipped"
    assert _remote_file(tmp_path, "CLAUDE.md") == "house rules, edited by a reviewer\n"
    assert "return 1" in _remote_file(tmp_path, "src/cart.py")


@NO_VERIFY
def test_a_reviewer_bots_status_reply_starts_no_fix_pass(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """A reviewer bot answers every ask with "still working": that reply starts a fix pass with nothing to
    change, and asking again would make it reply again, round after round."""
    _build_and_ship(client, llm, settings, tmp_path)
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["proxima"]}).is_success
    host.request_changes(1, "rename total()", author="ann")
    client.post(POLL)
    llm.script = [_rename(), *_built()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    client.post(STEP)
    asks = sum(1 for n in host.mrs[1].notes if n.body.startswith(LIMO_MARK))
    host.request_changes(1, "I'm still working on an earlier request on this one", author="proxima")
    assert client.post(POLL).json()["changes_requested"] == []  # a status reply: no fix pass at all
    assert get_status(settings, "shop", "TKT-1") == "review"
    client.post(POLL)
    assert sum(1 for n in host.mrs[1].notes if n.body.startswith(LIMO_MARK)) == asks
    log = client.get("/api/projects/shop/board/TKT-1").json()["merge_log"]
    assert any("Ignored a status reply from @proxima" in line["text"] for line in log)


@NO_VERIFY
def test_an_approved_mr_is_not_asked_again(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["proxima"]}).is_success
    host.approve(1)
    host.request_changes(1, "Approved, the review came back clean. Nit: rename total()", author="proxima")
    assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
    llm.script = [_rename(), *_built()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    client.post(POLL)
    assert host.mrs[1].reviewers == []
    assert not any("please review" in n.body for n in host.mrs[1].notes[1:])


@NO_VERIFY
def test_fixes_made_after_the_mr_was_merged_ship_as_a_follow_up_mr(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """A person merges the MR while Build is still fixing review comments: the ticket stays done, the
    worktree waits for the run, and the run's fixes open a follow-up MR from a branch of their own."""
    _build_and_ship(client, llm, settings, tmp_path)
    host.request_changes(1, "rename total() to cart_total()", author="sonar")
    client.post(POLL)
    script = [_rename(), *_built()]

    def respond(request: object) -> object:
        if len(script) == 3:  # the fix pass is under way: the MR is merged by hand and Limo sees it
            host.merge(1)
            assert client.post(POLL).json()["merged"] == ["TKT-1"]
        return script.pop(0)

    llm.responder = respond  # type: ignore[assignment]
    run = client.post(STEP).json()["run"]
    assert run["args"] == "review=1"
    wait_run(client, run["id"])
    assert get_status(settings, "shop", "TKT-1") == "built"  # the fix pass moved the done ticket
    assert client.post(STEP).json()["reason"] == "shipped"
    assert get_status(settings, "shop", "TKT-1") == "done"
    follow = host.mrs[2]
    assert (follow.branch, follow.base, follow.state) == ("limo/TKT-1-followup-1", "main", "open")
    assert "(follow-up of !1)" in follow.title
    assert host.mrs[1].state == "merged"
    host.merge(2)
    assert client.post(POLL).json()["merged"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "done"


@NO_VERIFY
def test_a_run_after_the_merge_that_changed_nothing_opens_no_follow_up(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    host.merge(1)
    client.post(POLL)
    set_status(settings, "shop", "TKT-1", "review")  # a stopped run's status change after the merge
    assert client.post(STEP).json()["reason"] == "shipped"
    assert get_status(settings, "shop", "TKT-1") == "done"
    assert list(host.mrs) == [1]


@NO_VERIFY
def test_a_fix_pass_that_only_asks_questions_still_answers_on_the_mr(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """No code change, so no new commit to ask about: its answers still reach the reviewer, once."""
    _build_and_ship(client, llm, settings, tmp_path)
    host.request_changes(1, "Should totals include tax?", author="ann")
    client.post(POLL)
    report = "work/reports/TKT-1-build-review-1.md"
    answer = "❓ 1. include tax → only for EU carts, or for all?\n"
    llm.script = [tool_use("write_file", {"path": report, "content": answer}), *_built()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    client.post(STEP)
    client.post(POLL)
    client.post(POLL)
    answered = [n.body for n in host.mrs[1].notes if "only for EU carts" in n.body]
    assert len(answered) == 1 and answered[0].startswith(LIMO_MARK)


@pytest.mark.parametrize("settings", [{"verify_stage": False, "review_round_limit": 2}], indirect=True)
def test_after_the_review_round_limit_a_person_decides_in_the_inbox(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    for n in (1, 2):
        host.request_changes(1, f"round {n}: rename total()", author="ann")
        assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
        llm.script = [_rename(), *_built()]
        wait_run(client, client.post(STEP).json()["run"]["id"])
        client.post(STEP)
    host.request_changes(1, "round 3: rename it again", author="ann")

    result = client.post(POLL).json()

    assert result["capped"] == ["TKT-1"] and result["changes_requested"] == []
    assert get_status(settings, "shop", "TKT-1") == "review"  # no fix pass on its own
    # Not sure (no high confidence): the resolver says in plain words what is left; only an escalation.
    llm.script = [
        final('```json\n{"type": "retry", "stage": "build", "why": "The reviewer wants a rename."}\n```')
    ]
    run = client.post(STEP).json()
    assert (run["reason"], run["run"]["agent"]) == ("resolving", "resolver")
    wait_run(client, run["run"]["id"])
    client.post(STEP)
    [item] = [i for i in client.get("/api/inbox").json() if i["kind"] == "escalation"]
    assert (item["ticket"], item["detail"]) == ("TKT-1", "The reviewer wants a rename.")
    assert item["reason"].startswith("Read the reviewer's last MR comment.")
    assert item["choices"] == ["build"]
    host.request_changes(1, "round 3b: and this", author="ann")
    assert client.post(POLL).json()["capped"] == []  # waits in the same escalation
    assert len([i for i in client.get("/api/inbox").json() if i["kind"] == "escalation"]) == 1


SURE_RETRY = final(
    "confidence: high\n"
    '```json\n{"type": "retry", "stage": "build", "why": "Code is left: the reviewer wants a rename."}\n```'
)


def _rounds(client: TestClient, llm: FakeLlm, host: FakeHost, names: tuple[str, ...]) -> None:
    for n in names:
        host.request_changes(1, f"round {n}: rename total()", author="ann")
        assert client.post(POLL).json()["changes_requested"] == ["TKT-1"]
        llm.script = [_rename(), *_built()]
        wait_run(client, client.post(STEP).json()["run"]["id"])
        client.post(STEP)


def _cap_settled_by_resolver(client: TestClient, llm: FakeLlm, host: FakeHost, comment: str) -> None:
    host.request_changes(1, comment, author="ann")
    assert client.post(POLL).json()["capped"] == ["TKT-1"]
    llm.script = [SURE_RETRY]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    client.post(STEP)


@pytest.mark.parametrize("settings", [{"verify_stage": False, "review_round_limit": 2}], indirect=True)
def test_at_the_round_limit_a_sure_resolver_sends_the_fix_pass_itself_but_not_twice_in_a_row(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """Code left that an agent can change, and the resolver is sure: it retries build with the newest
    comments, no Inbox. The next time the limit is hit with no person in between, a person decides."""
    _build_and_ship(client, llm, settings, tmp_path)
    _rounds(client, llm, host, ("1", "2"))
    _cap_settled_by_resolver(client, llm, host, "round 3: rename it again")
    assert get_status(settings, "shop", "TKT-1") == "planned"  # the fix pass is due, on its own
    assert [i for i in client.get("/api/inbox").json() if i["kind"] == "escalation"] == []
    llm.script = [_rename(), *_built()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    client.post(STEP)
    _rounds(client, llm, host, ("4",))
    _cap_settled_by_resolver(client, llm, host, "round 5: and again")
    [item] = [i for i in client.get("/api/inbox").json() if i["kind"] == "escalation"]
    assert item["ticket"] == "TKT-1" and get_status(settings, "shop", "TKT-1") == "review"


@NO_VERIFY
def test_a_comment_edited_between_the_fix_pass_and_its_push_still_sends_the_answers(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """The reviewer bot replaces its comment after the fix pass ran but before the push: a newer round's pass
    writes no answers, and the earlier pass's answers still go out with a check-these-items ask."""
    _build_and_ship(client, llm, settings, tmp_path)
    host.request_changes(1, "rename total()", author="ann")
    client.post(POLL)
    report = "work/reports/TKT-1-build-review-1.md"
    answer = "✅ 1. rename total() → cart_total() · proof: grep finds no total(\n"
    llm.script = [_rename(), tool_use("write_file", {"path": report, "content": answer}), *_built()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    host.edit_comment(1, "c1", "rename total(), and log it")
    client.post(POLL)  # round 2 opens before the push: another fix pass, which writes no answers
    llm.script = _built()
    run = client.post(STEP).json()["run"]
    assert run["args"] == "review=2"
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    client.post(POLL)
    asks = [n.body for n in host.mrs[1].notes if n.body.startswith(LIMO_MARK)]
    assert any("proof: grep finds no total(" in a and "Check these items" in a for a in asks)
    assert not any("list each gap" in a for a in asks[1:])


@NO_VERIFY
def test_a_fix_pass_without_answers_still_asks_to_check_the_fixes_only(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _build_and_ship(client, llm, settings, tmp_path)
    host.request_changes(1, "rename total()", author="ann")
    client.post(POLL)
    llm.script = [_rename(), *_built()]  # no answers file
    wait_run(client, client.post(STEP).json()["run"]["id"])
    client.post(STEP)
    client.post(POLL)
    ask = host.mrs[1].notes[-1].body
    assert "The agent pushed fixes for your comments: check they are addressed." in ask
    assert "list each gap" not in ask


@NO_VERIFY
def test_in_a_repo_with_ci_reviewers_are_asked_once_the_pipeline_passes(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """Reviewers never review code its own pipeline fails: asked once it is green; a red one is a fix pass."""
    add_cart_project(client, tmp_path, extra={".gitlab-ci.yml": "test:\n  script: [pytest]\n"})
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["proxima"]}).is_success
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = _built()
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    asked = lambda: [n for n in host.mrs[1].notes if "please review" in n.body]  # noqa: E731

    assert asked() == []
    host.mrs[1].ci = "running"
    client.post(POLL)
    assert asked() == []
    host.mrs[1].ci = "success"
    client.post(POLL)
    assert len(asked()) == 1
