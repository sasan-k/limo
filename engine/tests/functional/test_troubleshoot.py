"""One Markdown page with everything recorded about a ticket, to paste into a support chat; reading it
starts nothing and calls no host."""

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.agents.models import Run
from limo.agents.read_only import read_only_git
from limo.agents.tools import secret_file
from limo.config import Settings
from limo.summary.diagnose import audit_due
from tests.builders import wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use
from tests.functional.test_mr_catch_up import CI, POLL, _ship

NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)
URL = "/api/projects/shop/board/TKT-1/troubleshoot"


@NO_VERIFY
def test_the_troubleshooting_report_holds_the_ticket_its_mr_record_runs_moves_and_branch(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path, CI)
    host.mrs[1].ci = "running"
    client.post(POLL)
    runs_before = len(client.get("/api/projects/shop/board/TKT-1").json()["runs"])
    notes_before = len(host.mrs[1].notes)

    r = client.get(URL)

    assert r.status_code == 200 and r.headers["content-type"].startswith("text/plain")
    text = r.text
    if out := os.environ.get("TROUBLESHOOT_OUT"):
        Path(out).write_text(text)
    assert text.startswith("# Troubleshooting TKT-1: ")
    for heading in (
        "## Ticket",
        "## Limo's MR records",
        "## Merge log (oldest first)",
        "## Status changes (oldest first)",
        "## Runs (oldest first)",
        "## Resolver incidents (oldest first)",
        "## MR review rounds",
        "## Branch (local git, as of the last fetch)",
    ):
        assert heading in text
    assert "- ask_pending: 'new'" in text  # Limo's own flags, as stored
    assert "Reviewers are asked once the pipeline passes (running)" in text
    assert "### 1. build · succeeded" in text
    assert "→ review by limo" in text
    assert "- local commits not on origin/limo/TKT-1: 0" in text
    assert len(client.get("/api/projects/shop/board/TKT-1").json()["runs"]) == runs_before  # nothing started
    assert len(host.mrs[1].notes) == notes_before


def test_an_unknown_ticket_is_404(client: TestClient) -> None:
    assert client.get("/api/projects/nope/board/TKT-1/troubleshoot").status_code == 404


DIAGNOSE = f"{URL}/diagnose"
DIAGNOSIS = f"{URL}/diagnosis"
OUT = "work/troubleshoot/TKT-1/diagnosis.md"


@NO_VERIFY
def test_diagnose_runs_the_troubleshooter_on_the_records_with_read_only_access(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """Diagnose writes the records and the host's view, builds a view of links (work, project, ticket, Limo's
    source, transcripts) and starts the troubleshooter: it reads anything but secrets, runs read-only git,
    queries Limo's database read-only and writes only its diagnosis, shown by GET diagnosis."""
    _ship(client, llm, settings, tmp_path, CI)
    workspace = settings.workspaces_dir / "shop"
    (workspace / ".env").write_text("SECRET=1\n")
    assert client.get(DIAGNOSIS).json() == {"run": None, "text": None, "due": []}
    text = "# Diagnosis of TKT-1\n\n**Cause:** the pipeline is red on every push.\n"
    llm.script = [
        tool_use("read_file", {"path": "limo/engine/limo/runner/shipping.py", "end_line": 3}, "t1"),
        tool_use("read_file", {"path": "project/.env"}, "t2"),
        tool_use("db_query", {"sql": "SELECT agent, status FROM runs WHERE ticket = 'TKT-1'"}, "t3"),
        tool_use("db_query", {"sql": "DELETE FROM runs"}, "t4"),
        tool_use("run_command", {"argv": ["git", "-C", "project", "log", "--oneline", "-3"]}, "t5"),
        tool_use("run_command", {"argv": ["git", "-C", "project", "push"]}, "t6"),
        tool_use("write_file", {"path": "work/plans/TKT-1.md", "content": "no"}, "t7"),
        tool_use("write_file", {"path": OUT, "content": text}, "t8"),
        final("The pipeline is red on every push."),
    ]
    n = len(llm.requests)
    r = client.post(DIAGNOSE)
    assert r.status_code == 201 and r.json()["agent"] == "troubleshooter" and r.json()["ticket"] is None
    run = wait_run(client, r.json()["id"])
    assert run["status"] == "succeeded", run["error"]
    task = llm.requests[n].messages[0]["content"]
    assert task.startswith("troubleshoot=TKT-1")
    assert '<file path="work/troubleshoot/TKT-1/records.md">' in task
    assert '<file path="work/troubleshoot/TKT-1/host.md">' in task and "pipeline:" in task
    assert '<file path="work/troubleshoot/TKT-1/tokens.md">' in task and "# Token audit of TKT-1" in task
    calls = [c for c in client.get(f"/api/runs/{run['id']}/tool-calls").json() if c["name"] != "preload"]
    assert [c["status"] for c in calls] == [
        "ok",
        "rejected",
        "ok",
        "error",
        "ok",
        "rejected",
        "rejected",
        "ok",
    ]
    rows = llm.requests[n + 3].messages[-1]["content"][0]["content"]
    assert "agent\tstatus" in rows and "build\tsucceeded" in rows
    shown = client.get(DIAGNOSIS).json()
    assert shown["run"]["id"] == run["id"] and shown["text"] == text
    assert client.get("/api/projects/shop/board/TKT-1").json()["ticket"]["status"] == "review"
    llm.responder = lambda _: (time.sleep(0.5), final())[1]  # still running at the second press
    first = client.post(DIAGNOSE).json()
    assert client.post(DIAGNOSE).json()["error"]["code"] == "diagnose_running"
    wait_run(client, first["id"])


@pytest.mark.parametrize(
    ("argv", "allowed"),
    [
        (["git", "-C", "ticket", "log", "--oneline", "-5"], True),
        (["git", "--no-pager", "-C", "limo", "show", "HEAD:engine/limo/app.py"], True),
        (["git", "diff", "origin/main...HEAD", "--stat"], True),
        (["git", "push"], False),
        (["git", "commit", "-m", "x"], False),
        (["git", "checkout", "main"], False),
        (["git", "-C", "/etc", "log"], False),
        (["git", "-C", "../x", "log"], False),
        (["git", "diff", "--no-index", "/etc/passwd", "x"], False),
        (["git", "log", "--output=x"], False),
        (["git", "-c", "core.pager=sh", "log"], False),
        (["git", "reflog", "delete", "HEAD@{0}"], False),
    ],
)
def test_the_troubleshooter_runs_only_git_that_looks(argv: list[str], allowed: bool) -> None:
    assert (read_only_git(argv) is None) is allowed


def test_secret_files_are_never_read() -> None:
    for rel in ("project/.env", "limo/.env.local", "ticket/certs/server.pem", "x/id_rsa", ".netrc"):
        assert secret_file(rel), rel
    assert not secret_file("project/src/env.py") and not secret_file("project/.envrc.md")


def _run(agent: str) -> Run:
    return Run.model_validate(
        {"id": agent, "project": "p", "agent": agent, "requirement": None, "ticket": "TKT-1"}
        | {"status": "succeeded", "model": "m", "output": None, "error": None}
        | {"created_at": "2026-12-27", "finished_at": None}
    )


def test_an_audit_is_due_from_three_builds_three_resolver_runs_or_the_budget_spent() -> None:
    assert audit_due([_run("build"), _run("build"), _run("resolver"), _run("resolver")], None) == []
    three = [_run("build")] * 3 + [_run("resolver")] * 3
    assert audit_due(three, "budget spent: $5.10 of $5.00") == [
        "3 builds",
        "3 resolver runs",
        "budget spent: $5.10 of $5.00",
    ]
