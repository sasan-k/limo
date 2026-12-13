"""One Markdown page with everything recorded about a ticket, to paste into a support chat; reading it
starts nothing and calls no host."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm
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
