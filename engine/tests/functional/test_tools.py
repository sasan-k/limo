from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import add_cart_project, start_and_wait, write_workspace_file
from tests.fakes.llm import FakeLlm, tool_use


def _first_tool_result(llm: FakeLlm) -> dict[str, Any]:
    return llm.requests[1].messages[-1]["content"][0]


def test_ft_2_2_disallowed_tool_is_rejected_and_recorded(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-2.2 verify calling write_file gets a rejected tool_result and a rejected tool call row."""
    add_cart_project(client, tmp_path)
    llm.script = [tool_use("write_file", {"path": "x.txt", "content": "y"})]
    run = start_and_wait(client, "verify")
    assert run["status"] == "succeeded"
    result = _first_tool_result(llm)
    assert result["is_error"] is True
    assert result["content"] == "tool not allowed: write_file"
    calls = client.get(f"/api/runs/{run['id']}/tool-calls").json()
    assert [(c["seq"], c["name"], c["status"]) for c in calls] == [(1, "write_file", "rejected")]
    assert client.get(f"/api/runs/{run['id']}").json()["tool_calls"] == 1


def test_ft_2_3_build_reads_file_in_context_pack(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """FT-2.3 build reading src/cart.py (in the context pack) gets its content."""
    add_cart_project(client, tmp_path)
    llm.script = [tool_use("read_file", {"path": "src/cart.py"})]
    start_and_wait(client, "build")
    result = _first_tool_result(llm)
    assert result["content"] == "def total() -> int:\n    return 0\n"
    assert result["is_error"] is False


def test_ft_2_4_build_reads_outside_context_pack_marked(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """FT-2.4 (2026-12-07: Build may go outside the plan when it must) build reading src/payment.py (not in
    the context pack) gets it, marked as outside the pack."""
    add_cart_project(client, tmp_path)
    llm.script = [tool_use("read_file", {"path": "src/payment.py"})]
    run = start_and_wait(client, "build")
    result = _first_tool_result(llm)
    assert result["is_error"] is False
    assert result["content"] == "[src/payment.py: outside the context pack]\nSECRET = 1\n"
    calls = client.get(f"/api/runs/{run['id']}/tool-calls").json()
    assert calls[0]["status"] == "ok"


def test_ft_2_10_path_escape_is_rejected(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """FT-2.10 read_file with a path leaving the workspace is rejected."""
    add_cart_project(client, tmp_path)
    llm.script = [tool_use("read_file", {"path": "../outside.txt"})]
    start_and_wait(client, "plan")
    result = _first_tool_result(llm)
    assert result["is_error"] is True
    assert result["content"] == "path outside workspace: ../outside.txt"


def test_build_file_tools_take_any_path(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """Build has full control: read_file, list_files and write_file take an absolute path outside the
    workspace (a tool install, a linked dependency dir); other agents stay confined (FT-2.10)."""
    add_cart_project(client, tmp_path)
    outside = tmp_path / "tool-install"
    outside.mkdir()
    (outside / "version.txt").write_text("1.2.3\n")
    llm.script = [
        tool_use("read_file", {"path": str(outside / "version.txt")}, "tu_1"),
        tool_use("list_files", {"path": str(outside)}, "tu_2"),
        tool_use("write_file", {"path": str(outside / "pin.txt"), "content": "2.0.0\n"}, "tu_3"),
    ]
    start_and_wait(client, "build")
    results = [r.messages[-1]["content"][0] for r in llm.requests[1:4]]
    assert [r["is_error"] for r in results] == [False, False, False]
    assert results[0]["content"].endswith("1.2.3\n")
    assert "version.txt" in results[1]["content"]
    assert (outside / "pin.txt").read_text() == "2.0.0\n"


def test_edit_file_changes_only_the_text_named(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """edit_file replaces one exact piece of text and keeps the rest of the file (a whole-file rewrite from a
    partial read dropped context/api.md's header and sections); text that is missing or not unique is an
    error and nothing changes; replace_all changes every occurrence."""
    add_cart_project(client, tmp_path)
    doc = "# API\n## Style\n- a\n## Endpoints\n- x\n- x\n"
    write_workspace_file(settings, "shop", "context/api.md", doc)
    llm.script = [
        tool_use(
            "edit_file",
            {"path": "context/api.md", "old_text": "## Endpoints\n", "new_text": "## Endpoints\n- new\n"},
            "tu_1",
        ),
        tool_use("edit_file", {"path": "context/api.md", "old_text": "- x\n", "new_text": "- y\n"}, "tu_2"),
        tool_use("edit_file", {"path": "context/api.md", "old_text": "nope", "new_text": "z"}, "tu_3"),
        tool_use(
            "edit_file",
            {"path": "context/api.md", "old_text": "- x\n", "new_text": "- y\n", "replace_all": True},
            "tu_4",
        ),
    ]
    start_and_wait(client, "build")
    results = [r.messages[-1]["content"][0] for r in llm.requests[1:5]]
    assert [r["is_error"] for r in results] == [False, True, True, False]
    assert "occurs 2 times" in results[1]["content"]
    assert "not found" in results[2]["content"]
    edited = (settings.workspaces_dir / "shop/context/api.md").read_text()
    assert edited == "# API\n## Style\n- a\n## Endpoints\n- new\n- y\n- y\n"


def test_ft_2_11_missing_file_is_an_error(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """FT-2.11 read_file of a missing file gives an error tool_result and an error tool call."""
    add_cart_project(client, tmp_path)
    llm.script = [tool_use("read_file", {"path": "src/nope.py"})]
    run = start_and_wait(client, "plan")
    result = _first_tool_result(llm)
    assert result["is_error"] is True
    assert result["content"] == "file not found: src/nope.py"
    calls = client.get(f"/api/runs/{run['id']}/tool-calls").json()
    calls = [c for c in calls if c["name"] != "preload"]  # plan runs log their preloads first
    assert calls[0]["status"] == "error"


def test_ft_2_12_invalid_tool_input_is_an_error(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """FT-2.12 read_file without its required path gives invalid input."""
    add_cart_project(client, tmp_path)
    llm.script = [tool_use("read_file", {})]
    start_and_wait(client, "plan")
    result = _first_tool_result(llm)
    assert result["is_error"] is True
    assert result["content"].startswith("invalid input:")


def test_ft_2_13_failing_command_is_an_error(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """FT-2.13 run_command exiting non-zero gives an error tool_result with the exit code."""
    add_cart_project(client, tmp_path)
    llm.script = [tool_use("run_command", {"argv": ["false"]})]
    start_and_wait(client, "build")
    result = _first_tool_result(llm)
    assert result["is_error"] is True
    assert result["content"].startswith("command failed (exit 1)")


def test_failing_command_shows_the_end_of_its_stdout(
    client: TestClient, llm: FakeLlm, tmp_path: Path
) -> None:
    """A failing command's result carries its stderr and the tail of its stdout, where test runners and type
    checkers print why they failed; a long stdout is cut from the front."""
    add_cart_project(client, tmp_path)
    script = (
        "import sys; print('x' * 5000); print('FAILED test_cart.py::test_total'); sys.exit('task failed')"
    )
    llm.script = [tool_use("run_command", {"argv": ["python3", "-c", script]})]
    start_and_wait(client, "build")
    content = _first_tool_result(llm)["content"]
    assert content.startswith("command failed (exit 1): task failed\nstdout:\n…")
    assert content.endswith("FAILED test_cart.py::test_total")
    assert len(content) < 3_200


def test_grep_results_are_capped_and_lines_shortened(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """grep returns at most 50 matches, each line cut to 200 chars, plus a note on how many were left out."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "notes.txt", "".join(f"match {'x' * 300}\n" for _ in range(60)))
    llm.script = [tool_use("grep", {"pattern": "^match", "path": "notes.txt"})]
    start_and_wait(client, "plan")
    lines = _first_tool_result(llm)["content"].splitlines()
    assert len(lines) == 51
    assert all(len(line) <= len("notes.txt:60: ") + 200 for line in lines[:50])
    assert lines[-1] == "... 10 more matches; narrow the pattern or path"


RANGE_PLAN = """# TKT-1

## Context pack
- `src/cart.py:2-2` — range inside the backticks
- `src/payment.py`:1-1 — range after the backticks
- `notes.txt:2-3,5-6` — several ranges inside the backticks

## Steps
"""


def test_context_pack_line_ranges_inside_or_after_backticks(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """Build may read files whose pack entry has a range inside or after the backticks; several ranges
    read as one span from the first start to the last end."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", RANGE_PLAN)
    write_workspace_file(settings, "shop", "notes.txt", "".join(f"line {n}\n" for n in range(1, 9)))
    llm.script = [
        tool_use("read_file", {"path": "src/cart.py"}, "tu_1"),
        tool_use("read_file", {"path": "src/payment.py"}, "tu_2"),
        tool_use("read_file", {"path": "notes.txt"}, "tu_3"),
    ]
    start_and_wait(client, "build")
    results = [r.messages[-1]["content"][0] for r in llm.requests[1:4]]
    assert [r["is_error"] for r in results] == [False, False, False]
    assert results[0]["content"] == (
        "[src/cart.py: lines 2-2 of 2; the context pack names lines 2-2]\n    return 0\n"
    )
    assert results[1]["content"] == "SECRET = 1\n"
    assert results[2]["content"] == (
        "[notes.txt: lines 2-6 of 8; the context pack names lines 2-6]\n"
        "line 2\nline 3\nline 4\nline 5\nline 6\n"
    )


EDIT_PLAN = """# TKT-1

## Context pack
- `src/cart.py:2-2` — function to edit
- `notes.txt:2-6` — imitated

## Steps
### STEP-1 Edit
- file: `src/cart.py` (edit)
"""


def test_step_file_reads_whole_and_ranges_stay_in_pack(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """A file a step edits is readable whole despite its pack range; a ranged read returns the asked lines,
    also outside the pack range (Build reads further when it must), marked as a part of the file."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "work/plans/TKT-1.md", EDIT_PLAN)
    write_workspace_file(settings, "shop", "notes.txt", "".join(f"line {n}\n" for n in range(1, 9)))
    llm.script = [
        tool_use("read_file", {"path": "src/cart.py"}, "tu_1"),
        tool_use("read_file", {"path": "notes.txt", "start_line": 3, "end_line": 4}, "tu_2"),
        tool_use("read_file", {"path": "notes.txt", "start_line": 7, "end_line": 8}, "tu_3"),
    ]
    start_and_wait(client, "build")
    results = [r.messages[-1]["content"][0]["content"] for r in llm.requests[1:4]]
    assert results[0] == "def total() -> int:\n    return 0\n"
    assert results[1] == ("[notes.txt: lines 3-4 of 8; the context pack names lines 2-6]\nline 3\nline 4\n")
    assert results[2] == "[notes.txt: lines 7-8 of 8; the context pack names lines 2-6]\nline 7\nline 8\n"


def test_no_agent_reads_adr_records(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """ADRs are records for humans: read_file and grep never return them, for any agent but Build."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "context/adr/ADR-1.md", "# ADR-1: SQLite\nstatus: accepted\n")
    write_workspace_file(settings, "shop", "context/data.md", "# Data\n- SQLite, plain SQL\n")
    llm.script = [
        tool_use("read_file", {"path": "context/adr/ADR-1.md"}, "tu_1"),
        tool_use("grep", {"pattern": "SQLite", "path": "context"}, "tu_2"),
        tool_use("grep", {"pattern": "SQLite", "path": "context/adr"}, "tu_3"),
    ]
    run = start_and_wait(client, "plan")
    results = [m["content"][0] for m in (r.messages[-1] for r in llm.requests[1:])]
    assert results[0]["content"] == "read not allowed: context/adr/ADR-1.md (ADRs are records for humans)"
    assert results[1]["content"] == "context/data.md:2: - SQLite, plain SQL"
    assert results[2]["is_error"] is True
    calls = client.get(f"/api/runs/{run['id']}/tool-calls").json()
    calls = [c for c in calls if c["name"] != "preload"]  # plan runs log their preloads first
    assert [c["status"] for c in calls] == ["rejected", "ok", "rejected"]


def test_build_reads_adr_records(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """Build has full control of its worktree: it reads ADRs and grep finds them."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "context/adr/ADR-1.md", "# ADR-1: SQLite\nstatus: accepted\n")
    llm.script = [
        tool_use("read_file", {"path": "context/adr/ADR-1.md"}, "tu_1"),
        tool_use("grep", {"pattern": "SQLite", "path": "context/adr"}, "tu_2"),
    ]
    start_and_wait(client, "build")
    results = [r.messages[-1]["content"][0] for r in llm.requests[1:3]]
    assert "# ADR-1: SQLite" in results[0]["content"]
    assert results[1]["content"] == "context/adr/ADR-1.md:1: # ADR-1: SQLite"


def test_project_copy_of_fx_runs_as_factory_fx(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    """A run of the project's own scripts/fx.py (maybe from an older factory) runs the factory's fx."""
    add_cart_project(client, tmp_path)
    write_workspace_file(settings, "shop", "scripts/fx.py", "raise SystemExit('old copy')\n")
    llm.script = [
        tool_use("run_command", {"argv": ["python3", "scripts/fx.py", "status", "work", "TKT-1"]}, "tu_1"),
        tool_use("run_command", {"argv": ["./scripts/fx.py", "status", "work", "TKT-1"]}, "tu_2"),
    ]
    start_and_wait(client, "build")
    results = [r.messages[-1]["content"][0] for r in llm.requests[1:3]]
    assert [r["is_error"] for r in results] == [False, False]
    assert all(r["content"].startswith("TKT-1: status=") for r in results)


def test_long_command_output_keeps_head_and_tail(client: TestClient, llm: FakeLlm, tmp_path: Path) -> None:
    """A successful command's long output keeps its first 3,000 and last 1,000 chars and says how much was
    cut and how to narrow it; it stays in the context every later turn."""
    add_cart_project(client, tmp_path)
    script = "print('HEAD' + 'x' * 9000); print('5 passed')"
    llm.script = [tool_use("run_command", {"argv": ["python3", "-c", script]})]
    start_and_wait(client, "build")
    content = _first_tool_result(llm)["content"]
    assert content.startswith("HEAD")
    assert content.endswith("5 passed\n")
    assert "chars cut: narrow the command" in content
    assert len(content) < 4_200
