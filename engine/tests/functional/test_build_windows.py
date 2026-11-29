import re
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.agents.build_windows import windows
from limo.config import Settings
from limo.llm.ports import LlmRequest, LlmResponse
from tests.builders import add_cart_project, start_and_wait, write_workspace_file
from tests.fakes.llm import FakeLlm, final, tool_use

PROGRESS = "work/reports/TKT-1-build-progress.md"
WINDOW = re.compile(r"window=STEP-(\d+)\.\.STEP-(\d+)")


def _plan(steps: int, run: str = "all") -> str:
    body = "".join(f"### STEP-{n} Step {n}\n- file: `src/cart.py` (edit)\n\n" for n in range(1, steps + 1))
    return f"---\nrun: {run}\n---\n# TKT-1\n\n## Context pack\n- `src/cart.py`\n\n## Steps\n{body}## Do not\n"


def test_windows_split_long_full_builds_only() -> None:
    """A `run: all` plan longer than the window size splits into windows, the last one final; short plans,
    fix passes and size 0 run in one session; `from-STEP-n` windows start at STEP-n."""
    assert [(w.first, w.last, w.final) for w in windows(_plan(25), 10)] == [
        ("STEP-1", "STEP-10", False),
        ("STEP-11", "STEP-20", False),
        ("STEP-21", "STEP-25", True),
    ]
    assert windows(_plan(10), 10) == []
    assert windows(_plan(25, "fix-1"), 10) == []
    assert windows(_plan(25), 0) == []
    assert [w.first for w in windows(_plan(25, "from-STEP-12"), 10)] == ["STEP-12", "STEP-22"]


def _window_builder(stop_in: int | None) -> Callable[[LlmRequest], LlmResponse]:
    """Acts like a windowed build session: records each step of its window as passed in the progress file
    (all but the last, in window `stop_in`), then ends."""
    lines: list[str] = []
    window_no = 0

    def respond(request: LlmRequest) -> LlmResponse:
        nonlocal window_no
        if len(request.messages) > 1:
            return final()
        window_no += 1
        found = WINDOW.search(request.messages[0]["content"])
        assert found is not None
        first, last = int(found.group(1)), int(found.group(2))
        end = last - 1 if window_no == stop_in else last
        lines.extend(f"- STEP-{n} ✅ verify passed — files: src/cart.py" for n in range(first, end + 1))
        return tool_use("write_file", {"path": PROGRESS, "content": "\n".join(lines) + "\n"})

    return respond


def _build_tasks(llm: FakeLlm) -> list[str]:
    return [r.messages[0]["content"] for r in llm.requests if len(r.messages) == 1]


@pytest.mark.parametrize("settings", [{"build_window_steps": 5}], indirect=True)
def test_long_build_runs_one_fresh_session_per_window(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """A 12-step build with windows of 5 runs three fresh sessions in one run; each task names its window
    and the progress file; a stale progress file from an earlier try is removed first."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", _plan(12))
    write_workspace_file(settings, "shop", PROGRESS, "- STEP-5 ✅ stale\n")
    llm.responder = _window_builder(stop_in=None)
    run = start_and_wait(client, "build")
    assert run["status"] == "succeeded"
    tasks = _build_tasks(llm)
    assert [WINDOW.search(t).group(0) for t in tasks if WINDOW.search(t)] == [
        "window=STEP-1..STEP-5",
        "window=STEP-6..STEP-10",
        "window=STEP-11..STEP-12",
    ]
    assert tasks[-1].splitlines()[1].endswith(" final")
    assert all(f"progress: {PROGRESS}" in t for t in tasks)
    marks = [c for c in client.get(f"/api/runs/{run['id']}/tool-calls").json() if c["name"] == "window"]
    assert [m["target"] for m in marks] == ["STEP-1..STEP-5", "STEP-6..STEP-10", "STEP-11..STEP-12"]
    assert "stale" not in (settings.workspaces_dir / "shop" / PROGRESS).read_text()


@pytest.mark.parametrize("settings", [{"build_window_steps": 5}], indirect=True)
def test_window_that_stops_ends_the_build(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """A window whose last step did not pass ends the run: no later window starts."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", _plan(12))
    llm.responder = _window_builder(stop_in=2)
    start_and_wait(client, "build")
    assert len(_build_tasks(llm)) == 2
