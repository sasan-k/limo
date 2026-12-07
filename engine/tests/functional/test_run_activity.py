"""What a quiet run is doing now (GET /api/runs/{id}/activity): its live session's latest events, tool calls
in flight, its processes, its latest finished tool calls and the timeouts that end it."""

import os
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.agents.activity import RunActivity, summarize
from limo.app import Deps, create_app
from limo.config import Settings
from limo.executor.local import LocalExecutor
from tests.builders import add_cart_project, wait_run
from tests.fakes.cli import FakeCli
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data", agent_backend="claude-cli", agent_cwd=tmp_path / "cwd", _env_file=None
    )


@pytest.fixture
def cli() -> FakeCli:
    return FakeCli()


@pytest.fixture
def client(settings: Settings, llm: FakeLlm, cli: FakeCli) -> Iterator[TestClient]:
    deps = Deps(LocalExecutor(path_prefix=settings.scripts_dir), llm, FakeHost(), cli=cli)
    with TestClient(create_app(settings, deps)) as c:
        yield c


def test_activity_shows_the_live_session_then_only_the_record(
    client: TestClient, cli: FakeCli, settings: Settings, tmp_path: Path
) -> None:
    """While a session runs: its events in words, its finished tool calls and the timeouts; once it ends
    there is no live session, the finished calls stay."""
    add_cart_project(client, tmp_path)
    cli.hold = True
    cli.events = [
        {"type": "system", "subtype": "init"},
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "text", "text": "Running the tests now."},
                    {
                        "type": "tool_use",
                        "name": "mcp__limo__run_command",
                        "input": {"argv": ["pytest", "-q"]},
                    },
                ]
            },
        },
        {
            "type": "user",
            "message": {"content": [{"type": "tool_result", "content": "3 failed", "is_error": True}]},
        },
    ]
    run_id = client.post("/api/projects/shop/runs", json={"agent": "build", "ticket": "TKT-1"}).json()["id"]
    assert cli.started.wait(5)
    seen = cli.seen[0]
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call"}
    body["params"] = {"name": "read_file", "arguments": {"path": "src/cart.py"}}
    assert client.post(seen.mcp_path, json=body, headers={"Authorization": seen.auth}).status_code == 200

    live = client.get(f"/api/runs/{run_id}/activity").json()
    assert live["status"] == "running"
    assert live["session_started_at"] is not None and live["last_event_at"] is not None
    assert [(e["kind"], e["text"]) for e in live["events"]] == [
        ("system", "init"),
        ("says", "Running the tests now."),
        ("calls", "run_command pytest -q"),
        ("error", "3 failed"),
    ]
    assert live["in_flight"] == []
    assert [(c["name"], c["target"]) for c in live["last_calls"]][-1] == ("read_file", "src/cart.py")
    assert live["command_timeout_s"] == settings.command_timeout_s
    assert live["run_timeout_s"] == settings.run_timeout_s

    cli.release.set()
    wait_run(client, run_id)
    done = client.get(f"/api/runs/{run_id}/activity").json()
    assert done["session_started_at"] is None and done["events"] == []
    assert done["last_calls"][-1]["name"] == "read_file"


def test_activity_of_an_unknown_run_is_404(client: TestClient) -> None:
    r = client.get("/api/runs/nope/activity")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "run_not_found"


def test_a_tool_call_shows_in_flight_until_it_returns(tmp_path: Path) -> None:
    activity = RunActivity(proc_root=tmp_path / "no-proc")
    activity.session_started("r1", tmp_path)
    call = activity.tool_started("r1", "run_command", {"argv": ["npm", "test"]})
    view = activity.view("r1")
    assert view is not None
    assert [(c.name, c.target) for c in view.calls] == [("run_command", "npm test")]
    activity.tool_finished("r1", call)
    view = activity.view("r1")
    assert view is not None and view.calls == []
    activity.session_ended("r1")
    assert activity.view("r1") is None


def test_summaries_skip_noise_and_name_thinking() -> None:
    assert summarize({"type": "stream_event"}) == []
    assert summarize(
        {"type": "assistant", "message": {"content": [{"type": "thinking", "thinking": "hmm"}]}}
    ) == [("thinks", "hmm")]
    assert summarize({"type": "result", "subtype": "success"}) == [("done", "success")]


def _fake_proc(root: Path, ids: tuple[int, int], start_ticks: int, cmd: list[str], cwd: Path) -> None:
    pid, ppid = ids
    d = root / str(pid)
    d.mkdir(parents=True)
    rest = ["S", str(ppid)] + ["0"] * 17 + [str(start_ticks)] + ["0"] * 5
    (d / "stat").write_text(f"{pid} (x y) " + " ".join(rest))
    (d / "cmdline").write_bytes(b"\0".join(c.encode() for c in cmd) + b"\0")
    (d / "cwd").symlink_to(cwd)


def test_processes_are_the_runs_session_and_commands_in_its_workspace(tmp_path: Path) -> None:
    """From the engine's descendants: the `claude` session named after the run, commands in the run's
    workspace and everything under them; another run's session is left out."""
    proc, ws, other = tmp_path / "proc", tmp_path / "ws", tmp_path / "other"
    for d in (proc, ws / "sub", other):
        d.mkdir(parents=True)
    ticks = os.sysconf("SC_CLK_TCK")
    (proc / "uptime").write_text("1000.0 0.0")
    me = os.getpid()
    _fake_proc(proc, (101, me), 900 * ticks, ["claude", "-p", "--mcp-config", "/d/mcp/r1.json"], other)
    _fake_proc(proc, (102, me), 900 * ticks, ["claude", "-p", "--mcp-config", "/d/mcp/r2.json"], other)
    _fake_proc(proc, (103, me), 990 * ticks, ["mise", "exec", "--", "pytest"], ws / "sub")
    _fake_proc(proc, (104, 103), 991 * ticks, ["python", "-m", "pytest"], tmp_path)
    _fake_proc(proc, (105, 1), 991 * ticks, ["unrelated"], ws)
    got = RunActivity(proc_root=proc).processes("r1", ws)
    assert [(p.pid, p.elapsed_s) for p in got] == [(101, 100), (103, 10), (104, 9)]
    assert got[0].command == "claude -p --mcp-config /d/mcp/r1.json"


def test_only_the_latest_events_are_kept_under_concurrent_writers(tmp_path: Path) -> None:
    activity = RunActivity(proc_root=tmp_path)
    activity.session_started("r", tmp_path)
    threads = [
        threading.Thread(target=lambda: [activity.event("r", {"type": "assistant"}) for _ in range(200)])
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    view = activity.view("r")
    assert view is not None and len(view.events) == 30
