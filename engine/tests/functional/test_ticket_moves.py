import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.llm import FakeLlm, resolver_responder

STEP = "/api/projects/shop/step"
FIX = "split CartTotal into two helpers"


def _resolve(client: TestClient, settings: Settings, llm: FakeLlm, action: dict[str, Any]) -> dict[str, Any]:
    llm.responder = resolver_responder(settings.skills_dir, f"```json\n{json.dumps(action)}\n```")
    first = client.post(STEP).json()
    assert first["reason"] == "resolving"
    wait_run(client, first["run"]["id"])
    second: dict[str, Any] = client.post(STEP).json()
    return second


def _built_and_blocked(client: TestClient, tmp_path: Path, settings: Settings) -> None:
    """TKT-1 has a plan and its build ran once; then it got stuck."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "blocked", "build_tries=1")


def _escalation(client: TestClient) -> dict[str, Any]:
    item: dict[str, Any] = next(i for i in client.get("/api/inbox").json() if i["kind"] == "escalation")
    return item


def test_the_resolvers_replan_of_a_built_ticket_applies_at_once(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """The resolver is autonomous: a confident replan of a ticket whose build ran is applied with no human
    approval, its fix note goes to Plan, and the move says why (the audit)."""
    _built_and_blocked(client, tmp_path, settings)
    action = {"type": "replan", "fix": FIX, "source": "x", "why": "CartTotal is over the line limit"}
    assert _resolve(client, settings, llm, action)["reason"] == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "todo"
    report = (settings.workspaces_dir / "shop" / "work/reports/TKT-1-replan-1.md").read_text()
    assert f"\n{FIX}\nwhy: CartTotal is over the line limit\nevidence: x\n" in report
    assert not [i for i in client.get("/api/inbox").json() if i["kind"] == "escalation"]
    moved = client.get("/api/projects/shop/board/TKT-1").json()["moves"][0]
    assert (moved["from_status"], moved["to_status"], moved["by"]) == ("blocked", "todo", "limo")
    assert moved["reason"] == f"Resolver: re-plan ({FIX})"


def test_board_shows_why_a_ticket_moved(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """Each move keeps who made it and why: the resolver's retry carries its `why`, a hand-run fx says so."""
    _built_and_blocked(client, tmp_path, settings)
    _resolve(client, settings, llm, {"type": "retry", "stage": "build", "why": "flaky network in CI"})
    moves = client.get("/api/projects/shop/board/TKT-1").json()["moves"]
    assert [(m["to_status"], m["by"], m["reason"]) for m in moves] == [
        ("planned", "limo", "Resolver: retry build (flaky network in CI)"),
        ("blocked", "fx", "Set by hand with fx"),
    ]


def test_bundle_tells_the_resolver_about_the_review_loop(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """A ticket with MR review comments: the incident says it is built with its MR open, and the stuck
    fix pass is a Build problem."""
    _built_and_blocked(client, tmp_path, settings)
    reports = settings.workspaces_dir / "shop" / "work/reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "TKT-1-review-1.md").write_text("- @alice: rename total\n")
    _resolve(client, settings, llm, {"type": "retry", "stage": "build"})
    bundle = (settings.workspaces_dir / "shop" / "work/incidents/TKT-1-1.md").read_text()
    assert "- ticket status: blocked (build tries: 1)" in bundle
    assert "- review loop: TKT-1 is built and its MR is open" in bundle
    assert "work/reports/TKT-1-review-1.md" in bundle
    assert "latest report: work/reports/TKT-1-review-1.md" not in bundle
