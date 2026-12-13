from pathlib import Path

from fastapi.testclient import TestClient

from limo.config import Settings
from limo.projects.repo import ProjectRepo
from tests.builders import CART_PLAN, add_cart_project, start_and_wait
from tests.fakes.llm import FakeLlm

URL = "/api/projects/shop/tickets/TKT-1/build-model"


def plan(settings: Settings, ticket: str, complexity: str) -> None:
    """Rewrite the ticket's plan in the project's workspace with a `complexity:` line."""
    project = ProjectRepo(settings.db_path).get_by_name("shop")
    assert project is not None
    text = f"---\nticket: {ticket}\ncomplexity: {complexity}  # low | medium | high\n---\n{CART_PLAN}"
    (Path(project.workspace) / "work" / "plans" / f"{ticket}.md").write_text(text)


def build_model(client: TestClient, ticket: str = "TKT-1") -> dict[str, object]:
    found = client.get(f"/api/projects/shop/board/{ticket}").json()["build_model"]
    assert isinstance(found, dict)
    return found


def test_plan_complexity_picks_the_build_model(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """A plan saying `complexity: medium` builds with Sonnet 5; the ticket shows the plan picked it."""
    add_cart_project(client, tmp_path)
    plan(settings, "TKT-1", "medium")
    assert build_model(client) == {
        "model": "claude-sonnet-5",
        "source": "plan",
        "complexity": "medium",
        "plan_model": "claude-sonnet-5",
        "reason": None,
    }
    run = start_and_wait(client, "build")
    assert (run["model"], llm.requests[0].model) == ("claude-sonnet-5", "claude-sonnet-5")


def test_each_complexity_has_its_model(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    """low → Haiku 5.5, high → Opus 4.8."""
    add_cart_project(client, tmp_path)
    plan(settings, "TKT-1", "low")
    plan(settings, "TKT-3", "high")
    assert build_model(client)["model"] == "claude-haiku-5-5"
    assert build_model(client, "TKT-3")["model"] == "claude-opus-4-8"


def test_a_human_pick_wins_and_reset_returns_to_the_plan(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """A model set on the ticket builds it; DELETE goes back to the plan's pick."""
    add_cart_project(client, tmp_path)
    plan(settings, "TKT-1", "low")
    r = client.put(URL, json={"model": "claude-opus-5-5"})
    assert r.status_code == 200, r.text
    assert (r.json()["model"], r.json()["source"], r.json()["plan_model"]) == (
        "claude-opus-5-5",
        "user",
        "claude-haiku-5-5",
    )
    run = start_and_wait(client, "build")
    assert (run["model"], llm.requests[0].model) == ("claude-opus-5-5", "claude-opus-5-5")
    r = client.delete(URL)
    assert (r.json()["model"], r.json()["source"]) == ("claude-haiku-5-5", "plan")


def test_without_complexity_the_build_agent_model_holds(client: TestClient, tmp_path: Path) -> None:
    """A plan with no `complexity:` line (older plans): the build agent's model from Settings."""
    add_cart_project(client, tmp_path)
    assert client.put("/api/agents/build/model", json={"model": "claude-sonnet-5-5"}).status_code == 200
    assert build_model(client) == {
        "model": "claude-sonnet-5-5",
        "source": "agent",
        "complexity": None,
        "plan_model": None,
        "reason": None,
    }


def test_build_model_errors(client: TestClient, tmp_path: Path) -> None:
    """Unknown ticket → 404 ticket_not_found; a bad model id → 422 validation_error."""
    add_cart_project(client, tmp_path)
    r = client.put("/api/projects/shop/tickets/TKT-99/build-model", json={"model": "claude-haiku-5-5"})
    assert (r.status_code, r.json()["error"]["code"]) == (404, "ticket_not_found")
    r = client.put(URL, json={"model": "Claude Haiku!"})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "validation_error")
