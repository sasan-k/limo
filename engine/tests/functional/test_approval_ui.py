import os
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, get_status, wait_run, write_workspace_file
from tests.fakes.llm import FakeLlm, final, stage_responder, tool_use

BASE = "/api/projects/shop/tickets/TKT-1"
REPORT = "# TKT-1 build report\nresult: done\n"


def step(client: TestClient) -> Any:
    r = client.post("/api/projects/shop/step")
    assert r.status_code == 200
    return r.json()


def approval_items(client: TestClient) -> list[dict[str, Any]]:
    r = client.get("/api/inbox")
    assert r.status_code == 200
    return [i for i in r.json() if i["kind"] == "approval"]


def hold_after_plan(client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path) -> dict[str, Any]:
    """Manual mode; TKT-1's plan run finishes and holds the ticket; returns that run."""
    add_cart_project(client, tmp_path)
    r = client.put("/api/projects/shop/approval-mode", json={"approval_mode": "manual"})
    assert r.status_code == 200
    llm.responder = stage_responder(settings.skills_dir)
    run = step(client)["run"]
    assert wait_run(client, run["id"])["status"] == "succeeded"
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    return run


def test_ft_204_1_inbox_lists_the_ticket_awaiting_approval(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-204.1 In Manual mode the Inbox lists a ticket whose finished stage awaits approval."""
    plan = hold_after_plan(client, settings, llm, tmp_path)
    r = client.post(f"{BASE}/approve", json={})
    assert r.status_code == 200
    build = r.json()["run"]
    assert build["agent"] == "build"
    assert wait_run(client, build["id"])["status"] == "succeeded"
    items = approval_items(client)
    assert items == [
        {
            "id": build["id"],
            "project": "shop",
            "ticket": "TKT-1",
            "requirement": None,
            "question": None,
            "kind": "approval",
            "reason": "build finished (attempt 1); approve or reject",
            "detail": None,
            "created_at": items[0]["created_at"],
            "link": None,
            "stage": "build",
            "run_id": build["id"],
            "repo": None,
            "subject": None,
            "choices": [],
        }
    ]
    assert get_status(settings, "shop", "TKT-1") == "awaiting_approval"
    assert plan["id"] != build["id"]


def test_ft_204_2_rejected_ticket_leaves_the_inbox_for_its_plan_run(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-204.2 After a reject, the plan run that was held is no longer listed as an approval."""
    plan = hold_after_plan(client, settings, llm, tmp_path)
    r = client.post(f"{BASE}/reject", json={"note": "Add the empty-cart case"})
    assert r.status_code == 200
    assert plan["id"] not in [i["run_id"] for i in approval_items(client)]


def test_ft_204_3_auto_mode_lists_no_approval(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-204.3 In Auto mode a finished stage is not listed in the Inbox."""
    add_cart_project(client, tmp_path)
    llm.responder = stage_responder(settings.skills_dir)
    run = step(client)["run"]
    assert wait_run(client, run["id"])["status"] == "succeeded"
    assert get_status(settings, "shop", "TKT-1") == "planned"
    assert approval_items(client) == []


def test_ft_204_4_report_route_returns_the_run_report(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-204.4 The report route returns the text a build run wrote to its report file."""
    add_cart_project(client, tmp_path)
    llm.script = [
        tool_use("write_file", {"path": "work/reports/TKT-1-build-r0-1.md", "content": REPORT}),
        final(),
    ]
    r = client.post("/api/projects/shop/runs", json={"agent": "build", "ticket": "TKT-1"})
    assert r.status_code == 202
    assert wait_run(client, r.json()["id"])["status"] == "succeeded"
    r = client.get(f"/api/runs/{r.json()['id']}/report")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert r.text == REPORT
    run_id = r.url.path.split("/")[3]
    written = next(tmp_path.rglob("TKT-1-build-r0-1.md"))
    later = written.stat().st_mtime + 3600  # a later run rewrote it: not this run's report any more
    os.utime(written, (later, later))
    assert client.get(f"/api/runs/{run_id}/report").status_code == 404


def test_ft_204_5_report_not_found(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """FT-204.5 Unknown runs and runs without a report answer 404 with their error code."""
    add_cart_project(client, tmp_path)
    llm.script = [final()]
    r = client.post("/api/projects/shop/runs", json={"agent": "plan", "ticket": "TKT-1"})
    assert r.status_code == 202
    plan = wait_run(client, r.json()["id"])
    assert plan["status"] == "succeeded"
    r = client.get("/api/runs/nope/report")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "run_not_found"
    r = client.get(f"/api/runs/{plan['id']}/report")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "report_not_found"


def test_ft_204_6_file_older_than_the_run_is_not_its_report(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-204.6 A report file written before the run started is not that run's report."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/reports/TKT-1-build-r0-1.md", "old")
    llm.script = [final()]
    r = client.post("/api/projects/shop/runs", json={"agent": "build", "ticket": "TKT-1"})
    assert r.status_code == 202
    build = wait_run(client, r.json()["id"])
    assert build["status"] == "succeeded"
    r = client.get(f"/api/runs/{build['id']}/report")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "report_not_found"
