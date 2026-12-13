import subprocess
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.hosts.ports import LIMO_MARK
from limo.hosts.repo import MergeRequestRepo
from tests.builders import (
    add_cart_project,
    drive_to_review,
    get_status,
    set_auto_merge,
    ticket_dir,
    write_ticket_file,
    write_workspace_file,
)
from tests.fakes.llm import FakeLlm

S = "/api/projects/shop/step"
P = "/api/projects/shop/poll"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def _workspace(settings: Settings) -> Path:
    return settings.workspaces_dir / "shop"


def _wait_run(client: TestClient, run: dict) -> None:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if client.get(f"/api/runs/{run['id']}").json()["status"] in ("succeeded", "failed"):
            return
        time.sleep(0.02)
    raise AssertionError(f"run {run['id']} did not finish")


def _ship(client: TestClient, llm: FakeLlm, settings: Settings) -> None:
    drive_to_review(client, llm, settings)
    r = client.post(S)
    assert r.json()["reason"] == "shipped"


def test_ft_7_1_ship_pushes_ticket_branch_without_work(client, llm, settings, host, tmp_path):
    """FT-7.1 SC-24 OP-1:happy"""
    add_cart_project(client, tmp_path)
    drive_to_review(client, llm, settings)
    write_ticket_file(settings, "shop", "TKT-1", "src/cart.py", "def total() -> int:\n    return 1\n")
    write_workspace_file(settings, "shop", "work/reports/x.md", "local")
    write_workspace_file(settings, "shop", "work/reports/TKT-1-close.md", "closed\n")
    write_workspace_file(settings, "shop", "work/reports/TKT-10-close.md", "other ticket\n")
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", "the plan as built\n")
    r = client.post(S)
    assert r.status_code == 200
    assert r.json()["reason"] == "shipped"
    bare = tmp_path / "shop.git"
    assert "return 1" in _git(bare, "show", "limo/TKT-1:src/cart.py")
    shipped = _git(bare, "ls-tree", "-r", "--name-only", "limo/TKT-1").split()
    assert "work/reports/x.md" not in shipped
    assert "work/reports/TKT-10-close.md" not in shipped
    assert "work/reports/TKT-1-close.md" not in shipped  # code only: plans and reports stay local
    assert "the plan as built" not in _git(bare, "show", "limo/TKT-1:work/plans/TKT-1.md")
    mr = host.mrs[1]
    assert (mr.branch, mr.base, mr.state) == ("limo/TKT-1", "main", "open")
    assert get_status(settings, "shop", "TKT-1") == "review"


def test_ft_7_2_ship_enables_auto_merge_and_never_merges(client, llm, settings, host, tmp_path):
    """FT-7.2 SC-25 OP-4:happy"""
    add_cart_project(client, tmp_path)
    set_auto_merge(client)
    _ship(client, llm, settings)
    assert ("enable_auto_merge", 1) in host.calls
    assert not any(name == "merge" for name, _ in host.calls)


def test_ft_7_3_merged_mr_finishes_ticket(client, llm, settings, host, tmp_path):
    """FT-7.3 SC-26 OP-2:happy"""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    host.approve(1)
    host.merge(1)
    r = client.post(P)
    assert r.status_code == 200
    assert r.json()["merged"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "done"


def test_ft_7_4_unapproved_mr_changes_nothing(client, llm, settings, host, tmp_path):
    """FT-7.4 SC-27 OP-2:invalid-state"""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    r = client.post(P)
    assert r.json() == {
        "merged": [],
        "changes_requested": [],
        "commented": [],
        "waiting": [],
        "capped": [],
        "unparked": [],
        "retried": [],
        "triage": [],
    }
    assert get_status(settings, "shop", "TKT-1") == "review"


def test_ft_7_5_next_ticket_branches_from_merged_base(client, llm, settings, host, tmp_path):
    """FT-7.5 SC-28 OP-3:happy"""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    host.approve(1)
    host.merge(1)
    client.post(P)
    r = client.post(S)
    assert r.status_code == 200
    run = r.json()["run"]
    assert (run["agent"], run["ticket"]) == ("plan", "TKT-3")  # it has a plan: a re-plan, run by the runner
    _wait_run(client, run)
    assert not ticket_dir(settings, "shop", "TKT-1").exists()
    ws = ticket_dir(settings, "shop", "TKT-3")
    assert _git(ws, "rev-parse", "--abbrev-ref", "HEAD").strip() == "limo/TKT-3"
    assert _git(_workspace(settings), "rev-parse", "--abbrev-ref", "HEAD").strip() == "main"
    main_sha = _git(tmp_path / "shop.git", "rev-parse", "main").strip()
    check = subprocess.run(["git", "-C", str(ws), "merge-base", "--is-ancestor", main_sha, "HEAD"])
    assert check.returncode == 0


def test_ft_7_6_requested_changes_go_to_a_build_fix_pass(client, llm, settings, host, tmp_path):
    """FT-7.6 SC-29 OP-3:idempotency: review comments go to Build on the same branch, not to Plan."""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    host.request_changes(1, "rename total() to cart_total()")
    r = client.post(P)
    assert r.json()["changes_requested"] == ["TKT-1"]
    report = _workspace(settings) / "work/reports/TKT-1-review-1.md"
    assert "rename total() to cart_total()" in report.read_text()
    assert get_status(settings, "shop", "TKT-1") == "planned"
    r = client.post(S)
    run = r.json()["run"]
    assert (run["agent"], run["ticket"], run["args"]) == ("build", "TKT-1", "review=1")
    assert "rename total() to cart_total()" in run["note"]
    _wait_run(client, run)
    assert (
        _git(ticket_dir(settings, "shop", "TKT-1"), "rev-parse", "--abbrev-ref", "HEAD").strip()
        == "limo/TKT-1"
    )


def test_ft_7_7_reship_updates_existing_mr(client, llm, settings, host, tmp_path):
    """FT-7.7 OP-1:conflict"""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    host.request_changes(1, "rename total() to cart_total()")
    client.post(P)
    r = client.post(S)
    _wait_run(client, r.json()["run"])
    drive_to_review(client, llm, settings)
    write_ticket_file(settings, "shop", "TKT-1", "src/cart.py", "def total() -> int:\n    return 2\n")
    r = client.post(S)
    assert r.json()["reason"] == "shipped"
    assert len(host.mrs) == 1
    assert "return 2" in _git(tmp_path / "shop.git", "show", "limo/TKT-1:src/cart.py")


def test_ft_7_8_ship_is_idempotent(client, llm, settings, host, tmp_path):
    """FT-7.8 OP-1:idempotency, OP-4:idempotency"""
    add_cart_project(client, tmp_path)
    set_auto_merge(client)
    _ship(client, llm, settings)
    r = client.post(S)
    assert r.json()["reason"] != "shipped"
    assert len(host.mrs) == 1
    assert host.calls.count(("enable_auto_merge", 1)) == 1


def test_ft_7_9_host_failure_is_retried_by_next_step(client, llm, settings, host, tmp_path):
    """FT-7.9 OP-1:external-failure, OP-4:external-failure"""
    add_cart_project(client, tmp_path)
    drive_to_review(client, llm, settings)
    host.fail_next.add("open_merge_request")
    r = client.post(S)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "host_error"
    assert host.mrs == {}
    assert get_status(settings, "shop", "TKT-1") == "review"
    r = client.post(S)
    assert r.json()["reason"] == "shipped"
    assert len(host.mrs) == 1


def test_ft_7_11_poll_unknown_project(client, llm, settings, host, tmp_path):
    """FT-7.11 OP-2:not-found"""
    add_cart_project(client, tmp_path)
    r = client.post("/api/projects/nope/poll")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "project_not_found"


def test_ft_7_12_poll_is_idempotent_after_merge(client, llm, settings, host, tmp_path):
    """FT-7.12 OP-2:idempotency"""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    host.approve(1)
    host.merge(1)
    client.post(P)
    r = client.post(P)
    assert r.json()["merged"] == []
    assert get_status(settings, "shop", "TKT-1") == "done"


def test_ft_7_13_poll_with_nothing_shipped(client, llm, settings, host, tmp_path):
    """FT-7.13 OP-2:boundary"""
    add_cart_project(client, tmp_path)
    r = client.post(P)
    assert r.json() == {
        "merged": [],
        "changes_requested": [],
        "commented": [],
        "waiting": [],
        "capped": [],
        "unparked": [],
        "retried": [],
        "triage": [],
    }


def test_ft_7_14_poll_host_failure(client, llm, settings, host, tmp_path):
    """FT-7.14 OP-2:external-failure"""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    host.fail_next.add("merge_request_status")
    r = client.post(P)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "host_error"
    assert get_status(settings, "shop", "TKT-1") == "review"


def test_ship_leaves_auto_merge_off_unless_the_repo_sets_it(client, llm, settings, host, tmp_path):
    """Off by default: the MR opens without auto-merge and no check turns it on."""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    client.post(P)
    assert ("enable_auto_merge", 1) not in host.calls
    assert client.get("/api/projects/shop/repos/shop/auto-merge").json() == {"auto_merge": False}


def test_auto_merge_refused_at_open_is_turned_on_by_the_next_check(client, llm, settings, host, tmp_path):
    """GitLab refuses auto-merge before the MR's pipeline exists: the next check turns it on, once."""
    add_cart_project(client, tmp_path)
    set_auto_merge(client)
    drive_to_review(client, llm, settings)
    host.fail_next.add("enable_auto_merge")
    assert client.post(S).json()["reason"] == "shipped"
    assert not host.mrs[1].auto_merge
    client.post(P)
    client.post(P)
    assert host.mrs[1].auto_merge
    assert host.calls.count(("enable_auto_merge", 1)) == 1  # the refused call is not recorded


def test_turning_auto_merge_on_reaches_mrs_already_open(client, llm, settings, host, tmp_path):
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    set_auto_merge(client)
    client.post(P)
    assert host.mrs[1].auto_merge


def test_auto_merge_failure_still_records_the_mr(client, llm, settings, host, tmp_path):
    """Auto-merge refused by the repo: the MR is still recorded, so merging it by hand finishes the ticket."""
    add_cart_project(client, tmp_path)
    set_auto_merge(client)
    drive_to_review(client, llm, settings)
    host.fail_next.add("enable_auto_merge")
    assert client.post(S).json()["reason"] == "shipped"
    host.merge(1)
    assert client.post(P).json()["merged"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "done"


def test_ship_adopts_an_mr_opened_but_not_recorded(client, llm, settings, host, tmp_path):
    """An MR already open for the ticket branch (an earlier ship failed before recording it) is adopted, not
    opened again; once merged, the next poll finishes the ticket."""
    add_cart_project(client, tmp_path)
    drive_to_review(client, llm, settings)
    host.fail_next.add("enable_auto_merge")
    crash = patch.object(MergeRequestRepo, "add", side_effect=RuntimeError("crash before recording"))
    with crash, pytest.raises(RuntimeError):
        client.post(S)
    host.merge(1)
    assert client.post(S).json()["reason"] == "shipped"
    assert len(host.mrs) == 1
    assert client.post(P).json()["merged"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "done"


def test_ship_never_commits_linked_dependencies(client, llm, settings, host, tmp_path):
    """Installed dependencies linked into the ticket worktree are not part of its branch."""
    add_cart_project(client, tmp_path)
    (_workspace(settings) / "node_modules" / "pkg").mkdir(parents=True)
    drive_to_review(client, llm, settings)
    assert client.post(S).json()["reason"] == "shipped"
    files = _git(tmp_path / "shop.git", "ls-tree", "-r", "--name-only", "limo/TKT-1")
    assert "node_modules" not in files


def test_board_shows_each_tickets_mr_and_its_state(client, llm, settings, host, tmp_path):
    """Board and ticket details carry the ticket's MR/PR (number, link, state); none before shipping."""
    add_cart_project(client, tmp_path)
    board = "/api/projects/shop/board"
    assert all(t["mr"] is None for t in client.get(board).json()["tickets"])
    _ship(client, llm, settings)
    mr = {"number": 1, "url": "https://host.example/mr/1", "state": "open", "kind": "PR"}
    mr |= {"approved": False, "auto_merge": "off", "auto_merge_error": ""}
    assert client.get(f"{board}/TKT-1").json()["ticket"]["mr"] == mr
    host.merge(1)
    client.post(P)
    tkt1 = next(t for t in client.get(board).json()["tickets"] if t["id"] == "TKT-1")
    assert tkt1["mr"]["state"] == "merged"


def _card_mr(client: TestClient) -> dict:
    tickets = client.get("/api/projects/shop/board").json()["tickets"]
    return next(t for t in tickets if t["id"] == "TKT-1")["mr"]


def test_the_card_says_why_auto_merge_is_not_on(client, llm, settings, host, tmp_path):
    """A refusal keeps the host's reason on the ticket until a later check turns auto-merge on; with the
    repo setting off the card says so."""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    assert _card_mr(client)["auto_merge"] == "off"
    set_auto_merge(client)
    host.fail_next.add("enable_auto_merge")
    client.post(P)
    mr = _card_mr(client)
    assert (mr["auto_merge"], mr["auto_merge_error"]) == ("refused", "fake failure")
    client.post(P)
    assert (_card_mr(client)["auto_merge"], _card_mr(client)["auto_merge_error"]) == ("on", "")


def test_the_card_shows_an_approved_mr(client, llm, settings, host, tmp_path):
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    client.post(P)
    assert _card_mr(client)["approved"] is False
    host.approve(1)
    client.post(P)
    assert _card_mr(client)["approved"] is True
    texts = [e["text"] for e in _merge_log(client)]
    assert "Approved" in texts  # the ticket's steps show the approval as feedback, when it came


def _merge_log(client: TestClient) -> list[dict]:
    return client.get("/api/projects/shop/board/TKT-1").json()["merge_log"]


def test_the_ticket_logs_each_auto_merge_attempt(client, llm, settings, host, tmp_path):
    """The ticket details keep a merge log: a refusal with the host's reason (one line however often it is
    retried, with its count), then auto-merge on and what the host still waits for, then the merge."""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    assert [e["text"] for e in _merge_log(client)] == [
        "Auto-merge is off for this repo (Settings › repo › Auto-merge): a person merges it",
        "Asked for a review",
        "Opened !1",
    ]
    set_auto_merge(client)
    host.fail_next.add("enable_auto_merge")
    client.post(P)
    host.fail_next.add("enable_auto_merge")
    client.post(P)
    check, refused = _merge_log(client)[:2]
    assert refused["text"].startswith("The host refused auto-merge") and "fake failure" in refused["text"]
    assert (refused["tries"], refused["number"]) == (2, 1)
    # each check also says what it decided: one line, folded, always on top
    assert (check["kind"], check["tries"]) == ("check", 2) and check["text"].startswith("Nothing to do: ")
    client.post(P)
    client.post(P)
    texts = [e["text"] for e in _merge_log(client) if e["kind"] == "event"]
    assert texts[1] == "Auto-merge turned on"
    assert texts[0].startswith("Auto-merge is on; the host merges once its rules pass (")
    host.merge(1)
    client.post(P)
    assert _merge_log(client)[0]["text"] == "Merged"


def test_one_mrs_failed_check_is_logged_and_the_rest_still_run(client, llm, settings, host, tmp_path):
    """A host error on an MR's check is logged on its ticket; the check answers 502 as before."""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    host.fail_next.add("merge_request_status")
    assert client.post(P).status_code == 502
    assert _merge_log(client)[0]["text"] == "Check failed, tried again on the next one: fake failure"


def test_each_check_says_what_it_decided_and_what_the_mr_waits_for(client, llm, settings, host, tmp_path):
    """An MR check that changes nothing still leaves one line on the ticket: what the MR waits for. The same
    decision on later checks folds into that line (with its count), kept on top of the log."""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    for _ in range(3):
        client.post(P)
    top = _merge_log(client)[0]
    assert top["kind"] == "check" and top["tries"] == 3
    assert top["text"].startswith("Nothing to do: ") and "waiting for approval" in top["text"]
    host.approve(1)
    client.post(P)
    top = _merge_log(client)
    assert [e["kind"] for e in top[:2]] == ["check", "event"] and "a person merges it" in top[0]["text"]


def test_a_green_mr_nobody_approves_gets_a_plain_ask_to_approve_once_per_head(
    client, llm, settings, host, tmp_path
):
    """Green, nothing left to fix, and no approval long after Limo's last move: the reviewers get a comment
    with only "@reviewer review and approve" (a reviewer bot may approve on nothing else); once per head."""
    add_cart_project(client, tmp_path)
    _ship(client, llm, settings)
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["proxima"]}).is_success
    host.mrs[1].ci = "success"
    client.post(P)
    assert not any(n.body.endswith("@proxima review and approve") for n in host.mrs[1].notes)  # not yet
    with patch("limo.runner.shipping._age_s", return_value=3600.0):
        client.post(P)
        client.post(P)
    asks = [n.body for n in host.mrs[1].notes if n.body.endswith("review and approve")]
    assert asks == [f"{LIMO_MARK}\n@proxima review and approve"]
    assert any(e["text"].startswith("Asked @proxima to approve") for e in _merge_log(client))
