import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.inbox.repo import HoldRepo, NewHold
from limo.projects.repo import ProjectRepo
from tests.builders import add_cart_project, get_status, set_status, write_workspace_file
from tests.fakes.llm import FakeLlm, stage_responder


def post_step(client: TestClient, project: str = "shop") -> Any:
    return client.post(f"/api/projects/{project}/step")


def wait_for_run(client: TestClient, run_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] in ("succeeded", "failed"):
            return run
        time.sleep(0.02)
    raise AssertionError(f"run {run_id} did not finish")


@pytest.mark.parametrize(
    ("status", "agent"),
    [("todo", "plan"), ("planned", "build"), ("built", "verify"), ("verified", "close")],
)
def test_ft_5_1_step_starts_the_stage_for_the_ticket_status(
    client: TestClient, settings: Settings, tmp_path: Path, status: str, agent: str
) -> None:
    """FT-5.1 `step` starts the stage that matches the first ticket status."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", status)
    r = post_step(client)
    assert r.status_code == 200
    assert r.json()["reason"] == "started"
    assert r.json()["run"]["agent"] == agent
    assert r.json()["run"]["ticket"] == "TKT-1"


def test_ft_5_2_blocked_ticket_leaves_its_dependents_unstarted(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-5.2 TKT-1 blocked, TKT-3 done: TKT-2 waits on TKT-1 and is not started."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "blocked")
    set_status(settings, "shop", "TKT-3", "done")
    r = post_step(client)
    assert r.status_code == 200
    run = r.json()["run"]
    assert run is None or run["ticket"] != "TKT-2"


def test_ft_5_3_ticket_in_review_is_not_started(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-5.3 TKT-1 in review, TKT-3 done: `step` starts nothing."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "review")
    set_status(settings, "shop", "TKT-3", "done")
    r = post_step(client)
    assert r.status_code == 200
    assert r.json()["run"] is None
    assert r.json()["reason"] == "shipped"
    again = post_step(client)
    assert again.json()["run"] is None
    assert again.json()["reason"] == "no_ready_ticket"


def test_ft_5_4_one_run_at_a_time_and_stages_in_order(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-5.4 a step while a run is active starts nothing; runs go plan, build, verify, close; TKT-3
    is planned again only once TKT-1 is in review (its MR open waits for people, not for an agent)."""
    add_cart_project(client, tmp_path)
    llm.responder = stage_responder(settings.skills_dir)
    started: list[tuple[str, str]] = []
    for _ in range(16):
        first = post_step(client).json()
        if first["reason"] in ("no_ready_ticket", "ticket_limit"):
            break
        if first["reason"] == "shipped":
            continue
        assert first["reason"] == "started"
        second = post_step(client).json()
        assert second["reason"] == "run_active"
        started.append((first["run"]["agent"], first["run"]["ticket"]))
        wait_for_run(client, first["run"]["id"])
    else:
        raise AssertionError("step kept starting runs")
    stages = ("plan", "build", "verify", "close")
    assert started == [(stage, ticket) for ticket in ("TKT-1", "TKT-3") for stage in stages]
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert post_step(client).json()["reason"] == "no_ready_ticket"


def test_ft_5_5_build_run_starts_with_only_the_task_message(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-5.5 the build run's first LLM request holds exactly one message: the task."""
    add_cart_project(client, tmp_path)
    llm.responder = stage_responder(settings.skills_dir)
    for _ in range(2):
        r = post_step(client).json()
        assert r["reason"] == "started"
        wait_for_run(client, r["run"]["id"])
    build_system = (settings.skills_dir / "build" / "SKILL.md").read_text()
    first = next(req for req in llm.requests if req.system == build_system)
    assert len(first.messages) == 1


def test_ft_5_7_unknown_project_is_not_found(client: TestClient, tmp_path: Path) -> None:
    """FT-5.7 project `nope` gives 404 project_not_found."""
    add_cart_project(client, tmp_path)
    r = post_step(client, project="nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "project_not_found"


def test_ft_5_7b_no_tickets_yet_starts_nothing(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-5.7b a project with no map.yaml starts nothing; the runner never starts spec by itself."""
    add_cart_project(client, tmp_path)
    (settings.workspaces_dir / "shop" / "work" / "requirements" / "RQ-1" / "map.yaml").unlink()
    write_workspace_file(settings, "shop", "work/requirements/RQ-2/request.md", "Posts can be listed.")
    r = post_step(client)
    assert r.status_code == 200
    assert r.json() == {"run": None, "reason": "no_ready_ticket"}


def test_ft_5_8_broken_map_is_a_conflict(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    """FT-5.8 a map.yaml with an unknown key gives 409 map_invalid."""
    add_cart_project(client, tmp_path)
    write_workspace_file(
        settings, "shop", "work/requirements/RQ-1/map.yaml", "tickets:\n  - id: TKT-1\n    bogus: x\n"
    )
    r = post_step(client)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "map_invalid"


def test_ft_5_9_all_tickets_done_starts_nothing(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-5.9 with all three tickets done, `step` starts nothing."""
    add_cart_project(client, tmp_path)
    for ticket in ("TKT-1", "TKT-2", "TKT-3"):
        set_status(settings, "shop", ticket, "done")
    r = post_step(client)
    assert r.json()["run"] is None
    assert r.json()["reason"] == "no_ready_ticket"


def test_ft_5_10_same_ticket_in_two_projects_keeps_state_apart(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-5.10 TKT-1 review in shop leaves TKT-1 todo in blog; a step on blog plans TKT-1 there."""
    add_cart_project(client, tmp_path)
    add_cart_project(client, tmp_path, name="blog")
    set_status(settings, "shop", "TKT-1", "review")
    assert get_status(settings, "blog", "TKT-1") == "todo"
    r = post_step(client, project="blog")
    assert r.json()["reason"] == "started"
    assert r.json()["run"]["project"] == "blog"
    assert r.json()["run"]["agent"] == "plan"
    assert r.json()["run"]["ticket"] == "TKT-1"


def test_ft_5_11_unqueued_todo_tickets_are_never_planned(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-5.11 nothing queued: step starts nothing; queuing TKT-3 makes step plan TKT-3, not TKT-1."""
    add_cart_project(client, tmp_path, queue=False)
    r = post_step(client)
    assert r.json() == {"run": None, "reason": "no_ready_ticket"}
    assert client.put("/api/projects/shop/board/queue/TKT-3").status_code == 200
    r = post_step(client)
    assert r.json()["run"]["agent"] == "plan"
    assert r.json()["run"]["ticket"] == "TKT-3"


def test_ft_5_12_queued_ticket_waits_for_dependencies_and_stays_queued_until_done(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-5.12 the runner never writes a first plan: queued TKT-2 (no plan) waits, even once TKT-1 is done,
    until Plan plans it; it stays queued through a return to todo and leaves the queue when done."""
    add_cart_project(client, tmp_path, queue=False)
    assert client.put("/api/projects/shop/board/queue/TKT-2").status_code == 200
    assert post_step(client).json()["reason"] == "no_ready_ticket"
    set_status(settings, "shop", "TKT-1", "done")
    assert post_step(client).json()["reason"] == "no_ready_ticket"
    r = client.post("/api/projects/shop/plan")
    assert r.status_code == 202, r.text
    assert (r.json()["agent"], r.json()["args"], r.json()["note"]) == ("plan", "batch", "TKT-2")
    wait_for_run(client, r.json()["id"])
    set_status(settings, "shop", "TKT-2", "todo")
    assert client.get("/api/projects/shop/board").json()["queued"] == ["TKT-2"]
    set_status(settings, "shop", "TKT-2", "done")
    assert post_step(client).json()["reason"] == "no_ready_ticket"
    set_status(settings, "shop", "TKT-2", "todo")
    assert client.get("/api/projects/shop/board").json()["queued"] == []


def test_ft_5_13_active_ticket_limit(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    """FT-5.13 with max_active_tickets 1, a held built TKT-1 keeps queued TKT-3 from being re-planned."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "built")
    hold_ticket(settings, "shop", "TKT-1")
    r = post_step(client)
    assert r.json() == {"run": None, "reason": "ticket_limit"}


@pytest.mark.parametrize("settings", [{"max_active_tickets": 2}], indirect=True)
def test_ft_5_14_active_ticket_limit_is_configurable(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """FT-5.14 with max_active_tickets 2, queued TKT-3 is re-planned beside the held built TKT-1."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "built")
    hold_ticket(settings, "shop", "TKT-1")
    r = post_step(client)
    assert r.json()["run"]["agent"] == "plan"
    assert r.json()["run"]["ticket"] == "TKT-3"


def hold_ticket(settings: Settings, project: str, ticket: str) -> None:
    """Hold `ticket` the way a reached budget does, so the runner skips it."""
    found = ProjectRepo(settings.db_path).get_by_name(project)
    assert found is not None
    HoldRepo(settings.db_path).add(NewHold(found.id, ticket, "budget", "test hold"))
