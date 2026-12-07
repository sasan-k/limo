"""A run's story in plain words (GET /api/runs/{id}/activity › story, steps): the agent's narration lines,
its words, and its failed commands, kept after the run; a build's plan steps with how far it got."""

from pathlib import Path

from fastapi.testclient import TestClient

from limo.agents.build_windows import plan_steps
from limo.agents.story import Story
from limo.config import Settings
from limo.llm.ports import LlmResponse
from tests.builders import add_cart_project, start_and_wait, write_workspace_file
from tests.fakes.llm import FakeLlm, final, tool_use

PLAN = """# TKT-1

run: all

## Context pack
- `src/cart.py` — cart logic

## Steps
### STEP-1 Add total()
- file: `src/cart.py` (edit)
### STEP-2: Add tax
- file: `src/cart.py` (edit)
"""


def _says(text: str) -> LlmResponse:
    return LlmResponse(content=[{"type": "text", "text": text}], stop_reason="tool_use", model="fake")


def test_a_build_tells_its_story_and_its_steps(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """Narration lines become steps started, passed and problems, a change outside the plan and the agent's
    words; a failed command shows with its error; the plan's steps carry their state after the run ends."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", PLAN)
    narrate = _says("▶ STEP-1: add total() to the cart")
    narrate.content.append(
        {"type": "tool_use", "id": "tu_1", "name": "run_command", "input": {"argv": ["false"]}}
    )
    llm.script = [
        narrate,
        tool_use("read_file", {"path": "src/cart.py"}, "tu_2"),
        final(
            "⚠ STEP-1: the test fails on a missing import — trying: add the import\n"
            "↪ .mise.toml: zed 0.22.0 → 1.2.1, the version CI uses\n"
            "✅ STEP-1: total() returns the sum\n"
            "▶ STEP-2 — add tax\n"
            "The tax rate is not in the plan; I stop here."
        ),
    ]
    run = start_and_wait(client, "build")
    view = client.get(f"/api/runs/{run['id']}/activity").json()
    story = [(i["kind"], i["step"], i["text"]) for i in view["story"]]
    assert story == [
        ("step", "STEP-1", "add total() to the cart"),
        ("failed", None, "`false` failed"),
        ("problem", "STEP-1", "the test fails on a missing import — trying: add the import"),
        ("deviation", None, ".mise.toml: zed 0.22.0 → 1.2.1, the version CI uses"),
        ("passed", "STEP-1", "total() returns the sum"),
        ("step", "STEP-2", "add tax"),
        ("says", None, "The tax rate is not in the plan; I stop here."),
    ]
    assert view["story"][1]["detail"].startswith("command failed (exit 1)")
    steps = [(s["id"], s["title"], s["state"]) for s in view["steps"]]
    assert steps == [("STEP-1", "Add total()", "passed"), ("STEP-2", "Add tax", "running")]


def test_steps_before_a_resumed_build_passed_earlier() -> None:
    """With `run: from-STEP-2` the earlier steps show as passed in an earlier build; a final check and a
    stop are told too."""
    assert plan_steps(PLAN.replace("run: all", "run: from-STEP-2")) == [
        ("STEP-1", "Add total()", True),
        ("STEP-2", "Add tax", False),
    ]
    story = Story()
    story.add("t", {"type": "assistant", "message": {"content": [{"type": "text", "text": "▶ final check"}]}})
    story.add("t", {"type": "assistant", "message": {"content": [{"type": "text", "text": "⛔ lint fails"}]}})
    assert story.states == {"final check": "running"}
    assert [(i.kind, i.step, i.text) for i in story.items] == [
        ("step", "final check", "final check"),
        ("stopped", None, "lint fails"),
    ]
