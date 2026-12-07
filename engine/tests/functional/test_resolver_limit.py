import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, set_status, wait_run, write_workspace_file
from tests.fakes.llm import FakeLlm, resolver_responder

STEP = "/api/projects/shop/step"
INBOX = "/api/inbox"
RETRY = "```json\n" + json.dumps({"type": "retry", "stage": "build"}) + "\n```"
VERIFY_REPORT = """---
ticket: TKT-1
result: fail
route: human
---
# Verify report TKT-1

## Failures & findings
### R-1 test file exceeds size limit
- class: build

## Routing
Worst class build, but build_tries=6 so status=blocked.
"""


def _resolve_once(client: TestClient, settings: Settings) -> None:
    set_status(settings, "shop", "TKT-1", "blocked")
    first = client.post(STEP).json()
    assert first["reason"] == "resolving"
    wait_run(client, first["run"]["id"])
    assert client.post(STEP).json()["reason"] == "resolved"


def _two_resolves(client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm) -> None:
    add_cart_project(client, tmp_path)
    llm.responder = resolver_responder(settings.skills_dir, RETRY)
    for _ in range(3):  # the loop guard: 3 resolver runs
        _resolve_once(client, settings)
    set_status(settings, "shop", "TKT-1", "blocked")


def _add_plan_run(client: TestClient, settings: Settings) -> None:
    project_id = client.get("/api/projects").json()[0]["id"]
    now = datetime.now(UTC).isoformat()
    conn = sqlite3.connect(settings.db_path)
    try:
        conn.execute(
            "INSERT INTO runs (id, project_id, agent, ticket, status, model, created_at, finished_at,"
            " attempt) VALUES (?, ?, 'plan', 'TKT-1', 'succeeded', 'm', ?, ?, 2)",
            (uuid4().hex, project_id, now, now),
        )
        conn.commit()
    finally:
        conn.close()


def _escalation(client: TestClient) -> dict[str, Any]:
    return next(item for item in client.get(INBOX).json() if item["kind"] == "escalation")


def test_ft_10_15_limit_escalation_explains_itself(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-10.15 an escalation at the resolver limit names the trigger and digests the latest report, and so
    does the incident bundle; its run line says only how the agent session ended."""
    _two_resolves(client, tmp_path, settings, llm)
    write_workspace_file(settings, "shop", "work/reports/TKT-1-verify-r1-1.md", VERIFY_REPORT)
    assert client.post(STEP).json()["reason"] == "needs_human"
    item = _escalation(client)
    assert item["reason"] == "Retry build with a fix, replan, or abandon TKT-1?"
    assert "trigger: blocked" in item["detail"]
    assert "work/reports/TKT-1-verify-r1-1.md" in item["detail"]
    assert "R-1 test file exceeds size limit" in item["detail"]
    assert "build_tries=6" in item["detail"]
    bundle = (settings.workspaces_dir / "shop" / "work/incidents/TKT-1-4.md").read_text()
    assert "- latest report: work/reports/TKT-1-verify-r1-1.md" in bundle
    assert "- report digest: result: fail, route: human" in bundle
    assert "R-1 test file exceeds size limit" in bundle


def test_ft_10_16_plan_revision_resets_limit(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-10.16 resolver attempts before the latest plan revision do not count toward the limit."""
    _two_resolves(client, tmp_path, settings, llm)
    _add_plan_run(client, settings)
    assert client.post(STEP).json()["reason"] == "resolving"


def test_ft_10_17_human_reply_resets_limit(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-10.17 after a human reply is resolved, the ticket gets the resolver again when it is stuck."""
    _two_resolves(client, tmp_path, settings, llm)
    assert client.post(STEP).json()["reason"] == "needs_human"
    item = _escalation(client)
    run = client.post(f"{INBOX}/{item['id']}/continue", json={"response": "retry build"}).json()["run"]
    wait_run(client, run["id"])
    assert client.post(STEP).json()["reason"] == "resolved"
    set_status(settings, "shop", "TKT-1", "blocked")
    assert client.post(STEP).json()["reason"] == "resolving"


def test_ft_10_18_resolver_escalation_keeps_summary(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """FT-10.18 a resolver's escalate action shows its summary as the inbox item's detail."""
    add_cart_project(client, tmp_path)
    escalate = {"type": "escalate", "summary": "Tax rule unclear", "ask": "Include tax?"}
    llm.responder = resolver_responder(settings.skills_dir, "```json\n" + json.dumps(escalate) + "\n```")
    set_status(settings, "shop", "TKT-1", "blocked")
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "needs_human"
    item = _escalation(client)
    assert (item["reason"], item["detail"]) == ("Include tax?", "Tax rule unclear")
