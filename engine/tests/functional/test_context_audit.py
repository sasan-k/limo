import json
from pathlib import Path

from fastapi.testclient import TestClient

from limo.audit.analysis import analyse
from limo.config import Settings
from limo.llm.ports import LlmUsage
from tests.builders import add_cart_project, start_and_wait
from tests.fakes.llm import FakeLlm, final_with, tool_use


def _usage(sent: int) -> LlmUsage:
    return LlmUsage(input_tokens=10, cache_read_tokens=sent - 10, output_tokens=5)


def _reading_build(llm: FakeLlm) -> None:
    llm.script = [
        tool_use("read_file", {"path": "src/cart.py"}, "tu_1", _usage(1000)),
        tool_use("read_file", {"path": "src/cart.py"}, "tu_2", _usage(1200)),
        final_with(_usage(1400)),
    ]


def test_audit_is_on_by_default_and_off_records_nothing(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """Transcripts are recorded by default (the token audit needs them); switched off, a run writes no
    transcript and has no context report."""
    add_cart_project(client, tmp_path)
    assert client.get("/api/context-audit").json() == {"enabled": True}
    client.put("/api/context-audit", json={"enabled": False})
    _reading_build(llm)
    run = start_and_wait(client, "build")
    assert run["status"] == "succeeded"
    assert not (settings.transcripts_dir / f"{run['id']}.jsonl").exists()
    r = client.get(f"/api/runs/{run['id']}/context")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "transcript_not_found"


def test_audit_switched_on_reports_what_fills_the_context(
    client: TestClient, settings: Settings, llm: FakeLlm, tmp_path: Path
) -> None:
    """Switched on while the engine runs, a run's transcript yields its turns, its fixed part, each read's
    re-sent cost and the repeated reads; switched off again, the next run records nothing."""
    add_cart_project(client, tmp_path)
    assert client.put("/api/context-audit", json={"enabled": True}).json() == {"enabled": True}
    _reading_build(llm)
    run = start_and_wait(client, "build")
    report = client.get(f"/api/runs/{run['id']}/context").json()
    (session,) = report["sessions"]
    assert session["agent"] == "build"
    assert [t["context_tokens"] for t in session["turns"]] == [1000, 1200, 1400]
    assert session["first_context_tokens"] == 1000
    assert session["system_prompt_chars"] > 0 and session["tools_chars"] > 0
    assert session["task_chars"] == len("ticket=TKT-1")
    assert report["sent_tokens"] == 3600
    first, second = sorted(report["top_reads"], key=lambda r: r["turn"])
    assert (first["tool"], first["target"], first["resent_turns"]) == ("read_file", "src/cart.py", 2)
    assert first["resent_tokens"] == first["tokens"] * 2 and second["resent_turns"] == 1
    assert report["repeats"] == [
        {"tool": "read_file", "target": "src/cart.py", "count": 2, "chars": first["chars"] + second["chars"]}
    ]
    client.put("/api/context-audit", json={"enabled": False})
    _reading_build(llm)
    later = start_and_wait(client, "build")
    assert client.get(f"/api/runs/{later['id']}/context").status_code == 404


def test_cli_stream_events_count_one_turn_per_message() -> None:
    """The CLI streams one assistant event per content block with the same message id: one turn each,
    with MCP tool names shortened and list-shaped tool results measured by their text."""
    usage = {"input_tokens": 3, "cache_read_input_tokens": 500, "cache_creation_input_tokens": 97}
    use = {"type": "tool_use", "id": "a", "name": "mcp__limo__run_command", "input": {"command": "pytest"}}
    events = [
        {"type": "limo.session", "agent": "verify", "model": "m", "session": 1, "task": "ticket=TKT-1"},
        {
            "type": "assistant",
            "message": {"id": "m1", "content": [{"type": "text", "text": "hi"}], "usage": usage},
        },
        {"type": "assistant", "message": {"id": "m1", "content": [use], "usage": usage}},
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "a",
                        "content": [{"type": "text", "text": "x" * 400}],
                    }
                ]
            },
        },
        {"type": "assistant", "message": {"id": "m2", "content": [], "usage": usage}},
    ]
    report = analyse("r1", [json.dumps(e) for e in events])
    assert [t.turn for t in report.sessions[0].turns] == [1, 2]
    (read,) = report.top_reads
    assert (read.tool, read.target, read.chars, read.tokens, read.resent_turns) == (
        "run_command",
        "pytest",
        400,
        100,
        1,
    )
