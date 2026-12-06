import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, set_status, wait_run
from tests.fakes.llm import FakeLlm, resolver_responder

STEP = "/api/projects/shop/step"
AUDIT = "/api/projects/shop/resolver-audit"


def _report(action: dict[str, Any], diagnosis: str) -> str:
    return (
        f"---\nticket: TKT-1\nincident: 1\ntrigger: blocked\ndiagnosis: {diagnosis}\nconfidence: high\n---\n"
        "# Resolve report TKT-1 #1\n\n## Evidence\n- `work/reports/x.md:3` — stopped\n\n"
        "## Reasoning\nThe build stopped on a flaky network call.\n\n"
        f"## Action\n```json\n{json.dumps(action)}\n```\n"
    )


def _resolve(
    client: TestClient, settings: Settings, llm: FakeLlm, action: dict[str, Any], diagnosis: str
) -> None:
    llm.responder = resolver_responder(settings.skills_dir, _report(action, diagnosis))
    first = client.post(STEP).json()
    assert first["reason"] == "resolving"
    wait_run(client, first["run"]["id"])
    client.post(STEP)


def _stuck_built(client: TestClient, tmp_path: Path, settings: Settings) -> None:
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "blocked", "build_tries=1")


def test_audit_shows_why_who_what_and_the_move_it_caused(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """An applied resolver action: the audit says why the ticket went to the resolver, that the runner sent
    it, the resolver's diagnosis, reasoning and action, and the ticket move it caused."""
    _stuck_built(client, tmp_path, settings)
    _resolve(client, settings, llm, {"type": "retry", "stage": "build", "why": "flaky"}, "transient")
    [entry] = client.get(AUDIT).json()
    assert entry["ticket"] == "TKT-1"
    assert entry["trigger"] == "blocked"
    assert entry["why"] == "The ticket was blocked: a stage stopped and could not go on"
    assert entry["sent_by"] == "runner"
    assert entry["ticket_status"] == "blocked"
    assert entry["resolver_run"]["agent"] == "resolver"
    assert (entry["diagnosis"], entry["confidence"]) == ("transient", "high")
    assert entry["reasoning"] == "The build stopped on a flaky network call."
    assert (entry["outcome"], entry["outcome_text"]) == ("applied", "Applied: retry build")
    assert [(m["from_status"], m["to_status"]) for m in entry["moves"]] == [("blocked", "planned")]
    assert entry["report"] == "work/reports/TKT-1-resolve-1.md"
    assert entry["bundle"] == "work/incidents/TKT-1-1.md"


def test_audit_follows_a_suggestion_to_the_humans_pick(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """A re-plan suggestion reads as suggested until the human picks; then the pick and its move show."""
    _stuck_built(client, tmp_path, settings)
    _resolve(client, settings, llm, {"type": "replan", "fix": "split total()", "source": "x"}, "plan-shape")
    [entry] = client.get(AUDIT, params={"ticket": "TKT-1"}).json()
    assert entry["outcome"] == "suggested"
    assert entry["outcome_text"].startswith("Suggested to re-plan: split total()")
    assert entry["moves"] == []
    item = next(i for i in client.get("/api/inbox").json() if i["kind"] == "escalation")
    assert client.post(f"/api/inbox/{item['id']}/retry", json={"stage": "build"}).status_code == 200
    [entry] = client.get(AUDIT).json()
    assert (entry["outcome"], entry["outcome_text"]) == ("applied", "You chose Retry build in the Inbox")
    assert [(m["to_status"], m["reason"]) for m in entry["moves"]] == [
        ("planned", "You chose Retry build in the Inbox")
    ]


def test_audit_of_another_ticket_is_empty(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    _stuck_built(client, tmp_path, settings)
    _resolve(client, settings, llm, {"type": "retry", "stage": "build"}, "transient")
    assert client.get(AUDIT, params={"ticket": "TKT-3"}).json() == []
    assert client.get("/api/projects/nope/resolver-audit").status_code == 404
