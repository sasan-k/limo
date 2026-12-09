"""Token audit of a ticket or requirement: where its runs' tokens went, which turns refreshed the cache and
why, what was sent for nothing, what cannot be told; Analyze runs the auditor agent on it."""

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from limo.agents.models import Run, ToolCall
from limo.audit.analysis import analyse
from limo.audit.tokens import build_audit
from limo.config import Settings
from limo.cost.models import TokenCounts
from limo.llm.ports import LlmUsage
from tests.builders import add_cart_project, start_and_wait, wait_run
from tests.fakes.llm import FakeLlm, final, final_with, tool_use

AUDIT = "/api/projects/shop/token-audit"
REPORT = "work/audits/TKT-1/report.md"


def _turn(
    mid: str, at: str, read: int, write: int, tools: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    usage = {
        "input_tokens": 5,
        "cache_read_input_tokens": read,
        "cache_creation_input_tokens": write,
        "cache_creation": {"ephemeral_5m_input_tokens": write, "ephemeral_1h_input_tokens": 0},
        "output_tokens": 50,
    }
    return {
        "type": "assistant",
        "timestamp": at,
        "message": {"id": mid, "content": tools or [], "usage": usage},
    }


def _use(uid: str, path: str) -> dict[str, Any]:
    return {"type": "tool_use", "id": uid, "name": "mcp__limo__read_file", "input": {"path": path}}


def _result(uid: str, text: str) -> dict[str, Any]:
    block = {"type": "tool_result", "tool_use_id": uid, "content": [{"type": "text", "text": text}]}
    return {"type": "user", "message": {"content": [block]}}


def _run(run_id: str, status: str = "succeeded") -> Run:
    return Run(
        id=run_id,
        project="shop",
        agent="build",
        requirement=None,
        ticket="TKT-1",
        status=status,  # type: ignore[arg-type]
        model="m",
        output=None,
        error="timeout" if status == "failed" else None,
        created_at="2026-12-09T10:00:00+00:00",
        finished_at=None,
        tokens=TokenCounts(input=10, output=100, cache_read=9000, cache_write=8000),
        cost="0.100000",
    )


def _transcript() -> list[str]:
    head = {"type": "limo.session", "agent": "build", "model": "m", "session": 1, "task": "ticket=TKT-1"}
    events = [
        head,
        _turn("m1", "2026-12-09T10:00:00Z", 0, 3000, [_use("a", "src/cart.py")]),
        _result("a", "x" * 24000),
        _turn("m2", "2026-12-09T10:00:10Z", 3005, 6000, [_use("b", "src/cart.py")]),  # normal growth
        _result("b", "x" * 24000),
        _turn("m3", "2026-12-09T10:10:10Z", 0, 15000),  # 10 min later: the 5 min cache expired
        _turn("m4", "2026-12-09T10:10:20Z", 2000, 13000),  # 10 s later, most of the prompt missed
        {**head, "session": 2},
        _turn("n1", "2026-12-09T10:11:00Z", 0, 3000),  # a build window starts fresh
    ]
    return [json.dumps(e) for e in events]


def test_cache_refreshes_get_a_cause_and_waste_is_estimated() -> None:
    report = analyse("r1", _transcript(), top=1000)
    calls = [ToolCall(seq=1, name="run_command", target="pytest", status="error", summary="exit 1")]
    audit = build_audit("TKT-1", [(_run("r1"), calls, report), (_run("r2", "failed"), [], None)])
    causes = {(c.session, c.turn): c.cause for c in audit.refreshes}
    assert causes == {
        (1, 1): "session_start",
        (1, 3): "expired",
        (1, 4): "prefix_changed",
        (2, 1): "session_start",
    }
    expired = next(c for c in audit.refreshes if c.cause == "expired")
    assert (
        expired.tokens == 3005 + 6000 + 5
        and "10 min" in expired.detail
        and "read_file src/cart.py" in expired.detail
    )
    kinds = {w.kind for w in audit.waste}
    assert {"repeat_read", "large_result", "new_session", "failed_call", "failed_run"} <= kinds
    repeat = next(w for w in audit.waste if w.kind == "repeat_read")
    assert repeat.target == "read_file src/cart.py" and repeat.tokens == 6000
    first, bare = audit.runs
    assert (first.transcript, first.sessions, first.turns, first.failed_calls) == (True, 2, 5, 1)
    assert first.turn_rows[2].gap_s == 600
    assert not bare.transcript and bare.turn_rows == []
    assert any("1 of 2 runs have no transcript (build r2)" in u for u in audit.unknowns)
    assert audit.totals.cache_read == 18000 and audit.cost == "0.200000"
    assert audit.by_agent[0].runs == 2


def _usage(read: int, write: int) -> LlmUsage:
    return LlmUsage(input_tokens=10, cache_read_tokens=read, cache_write_tokens=write, output_tokens=5)


def _build(client: TestClient, llm: FakeLlm) -> dict[str, Any]:
    llm.script = [
        tool_use("read_file", {"path": "src/cart.py"}, "tu_1", _usage(0, 2000)),
        tool_use("read_file", {"path": "src/cart.py"}, "tu_2", _usage(2010, 300)),
        final_with(_usage(2320, 300)),
    ]
    return start_and_wait(client, "build")


def test_a_ticket_audit_lists_its_runs_turns_and_tools(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    run = _build(client, llm)
    audit = client.get(f"{AUDIT}/TKT-1").json()
    (row,) = audit["runs"]
    assert (row["run_id"], row["agent"], row["transcript"], row["turns"]) == (run["id"], "build", True, 3)
    assert [t["cache_read_tokens"] for t in row["turn_rows"]] == [0, 2010, 2320]
    assert all(t["at"] for t in row["turn_rows"])  # the API backend now stamps each turn
    assert audit["by_tool"][0]["tool"] == "read_file" and audit["by_tool"][0]["calls"] == 2
    assert [c["cause"] for c in audit["refreshes"]] == ["session_start"]
    assert any(w["kind"] == "repeat_read" for w in audit["waste"])
    assert client.get(f"{AUDIT}/TKT-9").json()["runs"] == []
    assert client.get(f"{AUDIT}/nope").status_code == 422


def test_analyze_runs_the_auditor_on_the_digest_and_shows_its_report(
    client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    build = _build(client, llm)
    assert client.get(f"{AUDIT}/TKT-1/analysis").json() == {"run": None, "report": None}
    assert client.post(f"{AUDIT}/TKT-9/analysis").json()["error"]["code"] == "nothing_to_audit"
    text = "# Token audit of TKT-1\n\nMost of it was one file read twice.\n"
    llm.script = [
        tool_use("read_file", {"path": f"work/audits/TKT-1/runs/build-{build['id'][:8]}.md"}, "tu_1"),
        tool_use("write_file", {"path": "work/plans/TKT-1.md", "content": "no"}, "tu_2"),
        tool_use("write_file", {"path": REPORT, "content": text}, "tu_3"),
        final(),
    ]
    r = client.post(f"{AUDIT}/TKT-1/analysis")
    assert r.status_code == 202 and r.json()["agent"] == "auditor" and r.json()["ticket"] is None
    run = wait_run(client, r.json()["id"])
    assert run["status"] == "succeeded"
    task = llm.requests[-4].messages[0]["content"]
    assert task.startswith("audit=TKT-1") and '<file path="work/audits/TKT-1/digest.md">' in task
    calls = client.get(f"/api/runs/{run['id']}/tool-calls").json()
    assert [c["status"] for c in calls if c["name"] != "preload"] == ["ok", "rejected", "ok"]
    workspace = settings.workspaces_dir / "shop"
    assert (workspace / "work/audits/TKT-1/skills/build.md").is_file()
    shown = client.get(f"{AUDIT}/TKT-1/analysis").json()
    assert shown["run"]["id"] == run["id"] and shown["report"] == text
    again = client.get(f"{AUDIT}/TKT-1").json()
    assert [r["agent"] for r in again["runs"]] == ["build"]  # the audit's own run is not audited
