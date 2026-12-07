import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from fastapi.testclient import TestClient

from limo.agents.tools import ToolBox, ToolContext
from limo.config import EXCLUSIVE_COMMANDS, Settings
from limo.executor.ports import CommandResult
from limo.projects.repo import ProjectRepo
from limo.runner.repo import StartedRepo
from tests.builders import CART_PLAN, add_cart_project, set_status
from tests.functional.test_runner import hold_ticket, post_step, wait_for_run


def start(client: TestClient, ticket: str) -> object:
    return client.post(f"/api/projects/shop/tickets/{ticket}/build")


def started(settings: Settings, ticket: str) -> None:
    found = ProjectRepo(settings.db_path).get_by_name("shop")
    assert found is not None
    StartedRepo(settings.db_path).add(found.id, ticket)


def test_start_build_runs_beside_the_ticket_under_way(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """With TKT-1 under way, Start build on planned TKT-3 builds it now, and its ticket details say a human
    started it."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "built")
    hold_ticket(settings, "shop", "TKT-1")
    set_status(settings, "shop", "TKT-3", "planned")
    r = start(client, "TKT-3")
    assert r.status_code == 200, r.text
    run = r.json()["run"]
    assert (run["agent"], run["ticket"], r.json()["reason"]) == ("build", "TKT-3", "started")
    wait_for_run(client, run["id"])
    detail = client.get("/api/projects/shop/board/TKT-3").json()
    assert (detail["started"], detail["waiting_on"]) == (True, [])


def test_start_build_refuses_a_ticket_waiting_for_dependencies(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """TKT-2 depends on TKT-1: Start build is refused until TKT-1 is done; a todo ticket never builds."""
    add_cart_project(client, tmp_path, extra={"work/plans/TKT-2.md": CART_PLAN})
    set_status(settings, "shop", "TKT-2", "planned")
    assert client.get("/api/projects/shop/board/TKT-2").json()["waiting_on"] == ["TKT-1"]
    r = start(client, "TKT-2")
    assert r.status_code == 409
    assert "TKT-1" in r.text
    r = start(client, "TKT-3")
    assert r.status_code == 409
    assert "todo" in r.text
    assert client.get("/api/projects/shop/board/TKT-3").json()["started"] is False


def test_started_ticket_is_re_planned_outside_the_limit(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """A started ticket sent back to todo is re-planned while TKT-1 holds the one active slot; it does not
    count toward the limit, and leaves the started set once done."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "built")
    hold_ticket(settings, "shop", "TKT-1")
    started(settings, "TKT-3")
    r = post_step(client)
    assert (r.json()["run"]["agent"], r.json()["run"]["ticket"]) == ("plan", "TKT-3")
    wait_for_run(client, r.json()["run"]["id"])
    set_status(settings, "shop", "TKT-3", "done")
    post_step(client)
    assert client.get("/api/projects/shop/board/TKT-3").json()["started"] is False


class _SlowExecutor:
    """Records how many commands run at once."""

    def __init__(self) -> None:
        self.running = 0
        self.most = 0
        self._lock = threading.Lock()

    def run(
        self, argv: Sequence[str], cwd: Path, timeout_s: float, env: Mapping[str, str] | None = None
    ) -> CommandResult:
        with self._lock:
            self.running += 1
            self.most = max(self.most, self.running)
        time.sleep(0.2)
        with self._lock:
            self.running -= 1
        return CommandResult(0, "ok", "")


def _together(argvs: list[list[str]], tmp_path: Path) -> int:
    executor = _SlowExecutor()
    tools = ToolBox(executor, 30, EXCLUSIVE_COMMANDS)
    ctx = ToolContext("build", tmp_path, tmp_path, None, {})
    threads = [
        threading.Thread(target=tools.call, args=(ctx, "run_command", {"argv": argv})) for argv in argvs
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return executor.most


def test_e2e_commands_of_two_runs_never_overlap(tmp_path: Path) -> None:
    """e2e tests bind fixed ports: two runs' e2e commands wait for one another; other commands do not."""
    e2e = [["npx", "playwright", "test"], ["mise", "run", "test"], ["mise", "run", "test:e2e"]]
    assert _together(e2e, tmp_path) == 1
    assert _together([["uv", "run", "pytest"], ["mise", "run", "test:ui"]], tmp_path) == 2


def test_the_runner_builds_a_ready_ticket_beside_the_ticket_under_way(
    client: TestClient, settings: Settings, tmp_path: Path
) -> None:
    """With max_active_tickets 1 and TKT-1 under way, a step builds planned TKT-3 on its own: a ready
    ticket waits only for a free run slot, never for a human."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "built")
    hold_ticket(settings, "shop", "TKT-1")
    set_status(settings, "shop", "TKT-3", "planned")
    r = post_step(client).json()
    assert (r["reason"], r["run"]["agent"], r["run"]["ticket"]) == ("started", "build", "TKT-3")
    wait_for_run(client, r["run"]["id"])
    assert client.get("/api/projects/shop/board/TKT-3").json()["started"] is False
