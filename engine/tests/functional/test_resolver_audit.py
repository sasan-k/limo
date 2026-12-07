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


def test_audit_shows_a_replan_the_resolver_applied_on_its_own(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """A confident replan of a built ticket is applied at once; the audit shows it and the move it caused."""
    _stuck_built(client, tmp_path, settings)
    _resolve(client, settings, llm, {"type": "replan", "fix": "split total()", "source": "x"}, "plan-shape")
    [entry] = client.get(AUDIT, params={"ticket": "TKT-1"}).json()
    assert entry["outcome"] == "applied"
    assert [m["to_status"] for m in entry["moves"]] == ["todo"]


def test_audit_of_another_ticket_is_empty(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    _stuck_built(client, tmp_path, settings)
    _resolve(client, settings, llm, {"type": "retry", "stage": "build"}, "transient")
    assert client.get(AUDIT, params={"ticket": "TKT-3"}).json() == []
    assert client.get("/api/projects/nope/resolver-audit").status_code == 404
