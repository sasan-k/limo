"""Plan on the Board: the runner never writes a first plan; one plan run plans every queued ticket that has
none, in a view of the repos on their default branch, writing only work/; planned tickets build once their
dependencies are done."""

import subprocess
import threading
from pathlib import Path

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.llm import FakeLlm, final, tool_use

PLAN = "/api/projects/shop/plan"
STEP = "/api/projects/shop/step"


def _fresh_cart(client: TestClient, settings: Settings, tmp_path: Path) -> None:
    """The cart project with TKT-1..3 queued and no plans yet."""
    add_cart_project(client, tmp_path)
    for ticket in ("TKT-1", "TKT-3"):
        (settings.workspaces_dir / "shop" / "work" / "plans" / f"{ticket}.md").unlink()


def test_plan_plans_every_queued_ticket_without_a_plan_in_one_run(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _fresh_cart(client, settings, tmp_path)
    assert client.post(STEP).json()["reason"] == "no_ready_ticket"  # the runner never writes a first plan
    llm.script = [
        tool_use("write_file", {"path": "work/plans/TKT-1.md", "content": "# TKT-1 plan\n"}, "tu_1"),
        tool_use("write_file", {"path": "work/plans/TKT-2.md", "content": "# TKT-2 plan\n"}, "tu_2"),
        tool_use("write_file", {"path": "shop/src/cart.py", "content": "hacked\n"}, "tu_3"),
        final(),
    ]
    r = client.post(PLAN)
    assert r.status_code == 202, r.text
    run = wait_run(client, r.json()["id"])
    assert (run["agent"], run["ticket"], run["status"]) == ("plan", None, "succeeded")
    task = llm.requests[0].messages[0]["content"]
    assert task.startswith("mode=batch tickets=TKT-1 TKT-2 TKT-3\nrepos: shop")
    assert "work/requirements/RQ-1/map.yaml" in task  # each requirement document once, in the prompt
    assert "write not allowed: shop/src/cart.py" in str(llm.requests[-1].messages)
    plans = settings.workspaces_dir / "shop" / "work" / "plans"
    assert (plans / "TKT-2.md").read_text() == "# TKT-2 plan\n"
    assert "hacked" not in (settings.workspaces_dir / "shop" / "src" / "cart.py").read_text()
    again = client.post(PLAN).json()  # TKT-3 got no plan: the next Plan plans only it
    assert again["note"] == "TKT-3"
    wait_run(client, again["id"])


def test_nothing_to_plan_without_queued_tickets(client: TestClient, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path, queue=False)
    r = client.post(PLAN)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "nothing_to_plan")


def test_a_planned_ticket_builds_only_once_its_dependencies_are_done(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """TKT-2 depends on TKT-1: with both planned, TKT-1 builds; TKT-2 waits until TKT-1 is done."""
    add_cart_project(client, tmp_path, queue=False)
    plans = settings.workspaces_dir / "shop" / "work" / "plans"
    (plans / "TKT-2.md").write_text((plans / "TKT-1.md").read_text())
    for ticket in ("TKT-2", "TKT-1"):
        set_status(settings, "shop", ticket, "planned")
    set_status(settings, "shop", "TKT-3", "done")
    llm.script = [final()]
    first = client.post(STEP).json()
    assert (first["run"]["agent"], first["run"]["ticket"]) == ("build", "TKT-1")
    wait_run(client, first["run"]["id"])
    set_status(settings, "shop", "TKT-1", "review")
    assert client.post(STEP).json()["reason"] == "shipped"
    assert client.post(STEP).json()["reason"] == "no_ready_ticket"  # TKT-2 waits: TKT-1 is not done
    set_status(settings, "shop", "TKT-1", "done")
    llm.script = [final()]
    second = client.post(STEP).json()
    assert (second["run"]["agent"], second["run"]["ticket"]) == ("build", "TKT-2")
    wait_run(client, second["run"]["id"])
    assert get_status(settings, "shop", "TKT-2") in ("planned", "built")


def test_the_board_shows_the_batch_plan_while_it_waits_or_runs(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    _fresh_cart(client, settings, tmp_path)
    gate = threading.Event()

    def slow(request: object) -> object:
        gate.wait(5)
        return final()

    llm.responder = slow
    run = client.post(PLAN).json()
    batch = client.get("/api/projects/shop/board").json()["batch"]
    assert batch["run_id"] == run["id"]
    assert batch["status"] in ("queued", "running")
    assert batch["tickets"] == ["TKT-1", "TKT-2", "TKT-3"]
    gate.set()
    wait_run(client, run["id"])
    assert client.get("/api/projects/shop/board").json()["batch"] is None


def test_plan_reads_the_latest_default_branch(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """A ticket merged since the clone was made: the plan sees its code."""
    _fresh_cart(client, settings, tmp_path)
    clone = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "shop.git"), str(clone)], check=True)
    (clone / "src" / "merged.py").write_text("NEW = 1\n")
    git = ["git", "-C", str(clone), "-c", "user.name=x", "-c", "user.email=x@x"]
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "another ticket merged"], check=True)
    subprocess.run([*git, "push", "-q", "origin", "main"], check=True)
    llm.script = [final()]
    wait_run(client, client.post(PLAN).json()["id"])
    assert (settings.workspaces_dir / "shop" / "src" / "merged.py").read_text() == "NEW = 1\n"
