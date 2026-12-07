import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.llm.ports import LlmError
from tests.builders import (
    add_cart_project,
    fx_env,
    get_status,
    set_status,
    ticket_dir,
    wait_run,
    write_workspace_file,
)
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, resolver_responder, tool_use

STEP = "/api/projects/shop/step"
INCIDENTS = "/api/projects/shop/incidents"
LABEL = "factory:needs-human"
QUESTION = "## Q-3 [open] Which currency?\n- blocks: TKT-1\n- answer:\n"


def _answer(action: dict[str, Any]) -> str:
    return f"```json\n{json.dumps(action)}\n```"


def _block_with(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, action: dict[str, Any]
) -> None:
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "blocked")
    llm.responder = resolver_responder(settings.skills_dir, _answer(action))


def _flow(client: TestClient) -> dict[str, Any]:
    first = client.post(STEP)
    assert first.status_code == 200
    assert first.json()["reason"] == "resolving"
    wait_run(client, first.json()["run"]["id"])
    second = client.post(STEP)
    assert second.status_code == 200
    return second.json()


def _ticket_line(settings: Settings) -> str:
    out = subprocess.run(
        ["fx", "tickets", "work"],
        cwd=settings.workspaces_dir / "shop",
        env=fx_env(settings, "shop"),
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return out.splitlines()[0]


def _tkt1_issue(host: FakeHost) -> Any:
    return next(issue for issue in host.issues.values() if issue.title.startswith("TKT-1:"))


def test_ft_19_1_answer_marks_question_answered(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-19.1 an answer action marks the open question answered and sends its ticket back to todo."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/requirements/RQ-1/questions.md", QUESTION)
    llm.responder = resolver_responder(
        settings.skills_dir,
        _answer({"type": "answer", "question": "Q-3", "answer": "use EUR", "source": "context/data.md:12"}),
    )
    body = _flow(client)
    text = (settings.workspaces_dir / "shop" / "work/requirements/RQ-1/questions.md").read_text()
    assert body["reason"] == "resolved"
    assert "## Q-3 [answered]" in text
    assert "- answer: use EUR (source: context/data.md:12)" in text
    assert get_status(settings, "shop", "TKT-1") == "todo"


def test_answer_unblocks_a_ticket_its_plan_blocked(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """Plan stopped TKT-1 as blocked on an open question; an answer action sends it back to todo, so plan
    runs again with the answer, and the bundle says the ticket has no plan yet."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/requirements/RQ-1/questions.md", QUESTION)
    set_status(settings, "shop", "TKT-1", "blocked")
    (settings.workspaces_dir / "shop" / "work/plans/TKT-1.md").unlink()
    llm.responder = resolver_responder(
        settings.skills_dir,
        _answer({"type": "answer", "question": "Q-3", "answer": "use EUR", "source": "human reply"}),
    )
    body = _flow(client)
    assert body["reason"] == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "todo"
    bundle = (settings.workspaces_dir / "shop" / "work/incidents/TKT-1-1.md").read_text()
    assert "- plan: none (work/plans/TKT-1.md missing" in bundle


def test_ft_19_2_edit_ticket_retitles(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """FT-19.2 an edit-ticket action retitles the ticket in the map and its issue; it is planned again."""
    _block_with(
        client,
        tmp_path,
        settings,
        llm,
        {"type": "edit-ticket", "title": "Cart total includes tax", "source": "x"},
    )
    body = _flow(client)
    nxt = client.post(STEP).json()
    assert body["reason"] == "resolved"
    assert _ticket_line(settings) == "TKT-1\tCart total includes tax\tRQ-1"
    assert _tkt1_issue(host).title == "TKT-1: Cart total includes tax"
    assert nxt["run"]["agent"] == "plan"
    assert nxt["run"]["ticket"] == "TKT-1"


def test_ft_19_3_invalid_action_escalates(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """FT-19.3 an action type outside the allowlist escalates to a human."""
    _block_with(client, tmp_path, settings, llm, {"type": "merge"})
    body = _flow(client)
    assert body["reason"] == "needs_human"
    assert LABEL not in _tkt1_issue(host).labels
    assert any(i["kind"] == "escalation" for i in client.get("/api/inbox").json())


def test_ft_19_4_replan_note_reaches_next_plan(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """FT-19.4 a replan action gives the next plan run a note; past 3 replans on its own judgment it
    escalates."""
    fix = "define IssueRef before the fake host step"
    _block_with(client, tmp_path, settings, llm, {"type": "replan", "fix": fix, "source": "x"})
    body = _flow(client)
    assert body["reason"] == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "todo"
    plan = client.post(STEP).json()
    assert plan["run"]["agent"] == "plan"
    wait_run(client, plan["run"]["id"])
    notes = [
        r
        for r in llm.requests
        if f"note: {fix}\nevidence: x\nfrom: resolver, incident TKT-1 #1" in r.messages[0]["content"]
    ]
    assert notes
    assert (
        "work/reports/TKT-1-replan-1.md, work/reports/TKT-1-resolve-1.md" in notes[0].messages[0]["content"]
    )
    report = (settings.workspaces_dir / "shop" / "work/reports/TKT-1-replan-1.md").read_text()
    assert f"{fix}\nevidence: x\n" in report
    for _ in range(2):  # the second and third replans still apply (REPLAN_LIMIT 3)
        set_status(settings, "shop", "TKT-1", "blocked")
        assert _flow(client)["reason"] == "resolved"
    set_status(settings, "shop", "TKT-1", "blocked")
    again = _flow(client)
    assert again["reason"] == "needs_human"
    assert LABEL not in _tkt1_issue(host).labels
    assert any(i["kind"] == "escalation" for i in client.get("/api/inbox").json())


def test_replan_a_human_asks_for_is_allowed_after_the_limit(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """The per-ticket replan limit covers the resolver's own judgment, not a replan a human asked for
    through inbox Continue."""
    replan = {"type": "replan", "fix": "verify STEP-9 with types only", "source": "x"}
    _block_with(client, tmp_path, settings, llm, replan)
    assert _flow(client)["reason"] == "resolved"
    for _ in range(2):
        set_status(settings, "shop", "TKT-1", "blocked")
        assert _flow(client)["reason"] == "resolved"
    set_status(settings, "shop", "TKT-1", "blocked")  # after 3 resolver runs the loop guard asks a human
    assert client.post(STEP).json()["reason"] == "needs_human"
    item = next(i for i in client.get("/api/inbox").json() if i["kind"] == "escalation")
    started = client.post(f"/api/inbox/{item['id']}/continue", json={"response": "Replan with run: all"})
    assert started.json()["reason"] == "resolving"
    wait_run(client, started.json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "todo"


@pytest.mark.parametrize(
    "action",
    [
        {"type": "answer", "question": "Q-9", "answer": "x", "source": "y"},
        {"type": "answer", "question": "Q-3", "answer": "", "source": "y"},
    ],
)
def test_ft_19_5_bad_answer_escalates(
    action: dict[str, Any], client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-19.5 an answer for an unknown question or with an empty answer escalates."""
    _block_with(client, tmp_path, settings, llm, action)
    write_workspace_file(settings, "shop", "work/requirements/RQ-1/questions.md", QUESTION)
    body = _flow(client)
    assert body["reason"] == "needs_human"


@pytest.mark.parametrize("title", ["", "a" * 121, "two\nlines"])
def test_ft_19_6_bad_title_escalates(
    title: str, client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-19.6 an edit-ticket title that is empty, too long or multi-line escalates and keeps the title."""
    _block_with(client, tmp_path, settings, llm, {"type": "edit-ticket", "title": title, "source": "x"})
    body = _flow(client)
    assert body["reason"] == "needs_human"
    assert _ticket_line(settings) == "TKT-1\tCart shows a total\tRQ-1"


def test_ft_19_7_host_failure_keeps_incident_open(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """FT-19.7 a host failure while retitling returns 502 host_error; the next step applies the action."""
    _block_with(
        client,
        tmp_path,
        settings,
        llm,
        {"type": "edit-ticket", "title": "Cart total includes tax", "source": "x"},
    )
    first = client.post(STEP)
    wait_run(client, first.json()["run"]["id"])
    host.fail_next.add("set_issue_title")
    failed = client.post(STEP)
    incidents = client.get(INCIDENTS).json()
    assert failed.status_code == 502
    assert "host_error" in failed.text
    assert incidents[0]["status"] == "open"
    assert client.post(STEP).json()["reason"] == "resolved"


@pytest.mark.parametrize("case", ["retry", "run_failed"])
def test_ft_19_8_resolve_report_written(
    case: str, client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-19.8 every applied incident writes its resolve report: the resolver output, or the failure."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "blocked")
    if case == "retry":
        llm.responder = resolver_responder(settings.skills_dir, _answer({"type": "retry", "stage": "build"}))
    else:
        llm.fail_with = LlmError("down")
    _flow(client)
    report = (settings.workspaces_dir / "shop" / "work/reports/TKT-1-resolve-1.md").read_text()
    if case == "retry":
        assert "retry" in report
    else:
        assert "resolver run failed" in report


def test_ft_19_9_escalate_action_needs_human(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """FT-19.9 an explicit escalate action sends the ticket to a human with the needs-human label."""
    _block_with(
        client,
        tmp_path,
        settings,
        llm,
        {"type": "escalate", "summary": "s", "ask": "Should totals include tax?"},
    )
    body = _flow(client)
    assert body["reason"] == "needs_human"
    assert LABEL not in _tkt1_issue(host).labels
    assert any(i["kind"] == "escalation" for i in client.get("/api/inbox").json())


def test_ft_19_10_answer_to_closed_question_escalates(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-19.10 an answer for a question that is not open escalates."""
    _block_with(
        client,
        tmp_path,
        settings,
        llm,
        {"type": "answer", "question": "Q-3", "answer": "EUR", "source": "y"},
    )
    closed = "## Q-3 [answered] Which currency?\n- blocks: TKT-1\n- answer: EUR\n"
    write_workspace_file(settings, "shop", "work/requirements/RQ-1/questions.md", closed)
    body = _flow(client)
    assert body["reason"] == "needs_human"


def test_ft_19_12_note_consumed_once(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-19.12 the replan note is passed to one plan run only."""
    fix = "define IssueRef before the fake host step"
    _block_with(client, tmp_path, settings, llm, {"type": "replan", "fix": fix, "source": "x"})
    _flow(client)
    plan = client.post(STEP).json()
    wait_run(client, plan["run"]["id"])
    llm.responder = None
    again = client.post(STEP).json()
    if again["run"] is not None:
        wait_run(client, again["run"]["id"])
    notes = [r for r in llm.requests if f"note: {fix}" in r.messages[0]["content"]]
    assert len(notes) == 1


YAML_REPLAN = """## Reasoning
- the plan writes ranges inside the backticks

```action
action: replan
fix: |
  In `## Context pack`, put line ranges after the closing backtick.
  Write builders.py as one span.
source: engine/limo/agents/context_pack.py:3; plans/TKT-20.md:82-85
```
"""


def test_action_block_in_yaml_form_is_applied(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """A resolver answer written as an ```action block with `action:` and `key: |` lines is applied
    like the JSON form (here: replan with a two-line fix)."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "blocked")
    llm.responder = resolver_responder(settings.skills_dir, YAML_REPLAN)
    assert _flow(client)["reason"] == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "todo"
    plan = client.post(STEP).json()
    wait_run(client, plan["run"]["id"])
    note = (
        "note: In `## Context pack`, put line ranges after the closing backtick.\n"
        "Write builders.py as one span."
    )
    assert any(note in r.messages[0]["content"] for r in llm.requests)


def test_a_failed_resolver_escalates_with_the_real_errors_and_retry_stage_skips_it(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm, host: FakeHost
) -> None:
    """Build fails (an unsupported model) and the resolver fails the same way: the escalation names both
    errors; Retry build from the Inbox sends the ticket back to planned and runs build, no resolver."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.fail_with = LlmError("model claude-x is not supported")
    build = client.post(STEP).json()
    assert build["run"]["agent"] == "build"
    wait_run(client, build["run"]["id"])
    resolving = client.post(STEP).json()
    assert resolving["reason"] == "resolving"
    wait_run(client, resolving["run"]["id"])
    assert client.post(STEP).json()["reason"] == "needs_human"
    item = next(i for i in client.get("/api/inbox").json() if i["kind"] == "escalation")
    assert item["stage"] == "build"
    assert "- build run failed: " in item["detail"] and "not supported" in item["detail"]
    assert "- resolver run failed: " in item["detail"]
    assert host.issues[1].comments == []  # stuck traffic stays in the Inbox
    llm.fail_with = None
    llm.script = []
    retried = client.post(f"/api/inbox/{item['id']}/retry").json()
    assert (retried["reason"], retried["run"]["agent"], retried["run"]["ticket"]) == (
        "started",
        "build",
        "TKT-1",
    )
    assert all(i["kind"] != "escalation" for i in client.get("/api/inbox").json())
    assert host.issues[1].comments == []
    assert client.post(f"/api/inbox/{item['id']}/retry").status_code == 404


def test_a_retry_build_note_reaches_the_next_build_once(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """Ask the resolver "bump zed and continue": retry build with a note; the next build gets it, once."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned", "build_tries=1")
    note = "bump zed in mise.toml to 1.2.1, then continue"
    action = {"type": "retry", "stage": "build", "note": note, "why": "local zed is older than CI's"}
    llm.responder = resolver_responder(settings.skills_dir, _answer(action))
    ask = client.post("/api/projects/shop/tickets/TKT-1/resolver", json={"text": "bump zed and continue"})
    wait_run(client, ask.json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "resolved"
    llm.responder = None
    build = client.post(STEP).json()["run"]
    assert (build["agent"], build["args"]) == ("build", None)
    assert build["note"].startswith(
        f"{note}\nwhy: local zed is older than CI's\nhuman asked: bump zed and continue\n"
    )
    assert build["note"].endswith("from: resolver, incident TKT-1 #1 (work/reports/TKT-1-resolve-1.md)")
    wait_run(client, build["id"])
    task = next(r for r in llm.requests if r.system and "Implement one ticket" in r.system)
    assert f"note: {note}" in task.messages[0]["content"]
    set_status(settings, "shop", "TKT-1", "planned")
    again = client.post(STEP).json()
    assert again.get("run") is None or again["run"]["note"] is None  # consumed once


def test_a_retry_note_for_another_stage_is_refused(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    action = {"type": "retry", "stage": "plan", "note": "do something"}
    _block_with(client, tmp_path, settings, llm, action)
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "needs_human"


def test_a_fresh_retry_rebuilds_from_clean_code(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """retry build with fresh: the worktree's uncommitted code from earlier tries is dropped first."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [tool_use("write_file", {"path": "src/leftover.py", "content": "half done\n"}), final()]
    wait_run(client, client.post(STEP).json()["run"]["id"])  # stops: the ticket stays planned
    leftover = ticket_dir(settings, "shop", "TKT-1") / "src/leftover.py"
    assert leftover.is_file()
    action = {"type": "retry", "stage": "build", "fresh": True, "why": "earlier tries left a broken tree"}
    llm.responder = resolver_responder(settings.skills_dir, _answer(action))
    assert _flow(client)["reason"] == "resolved"
    assert not leftover.exists()
    assert get_status(settings, "shop", "TKT-1") == "planned"
