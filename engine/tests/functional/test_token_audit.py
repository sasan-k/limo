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
    assert "## High cost runs" in task
    calls = client.get(f"/api/runs/{run['id']}/tool-calls").json()
    assert [c["status"] for c in calls if c["name"] != "preload"] == ["ok", "rejected", "ok"]
    workspace = settings.workspaces_dir / "shop"
    assert (workspace / "work/audits/TKT-1/skills/build.md").is_file()
    shown = client.get(f"{AUDIT}/TKT-1/analysis").json()
    assert shown["run"]["id"] == run["id"] and shown["report"] == text
    again = client.get(f"{AUDIT}/TKT-1").json()
    assert [r["agent"] for r in again["runs"]] == ["build"]  # the audit's own run is not audited


def _spent(run_id: str, cost: str, output: int = 1000, **more: Any) -> Run:
    tokens = TokenCounts(input=0, output=output, cache_read=100_000, cache_write=10_000)
    return _run(run_id).model_copy(update={"cost": cost, "tokens": tokens, **more})


def _history(cost: str = "0.100000") -> dict[str, list[Run]]:
    return {"build": [_spent(f"old{n}", cost) for n in range(3)]}


def test_high_cost_runs_are_picked_by_dollars_with_their_share_and_usual_cost() -> None:
    cheap_but_big = _spent("big", "0.050000").model_copy(
        update={"tokens": TokenCounts(input=0, output=0, cache_read=9_000_000, cache_write=0)}
    )
    items = [(cheap_but_big, [], None), (_spent("dear", "0.800000"), [], None)]
    (dear,) = build_audit("TKT-1", items, history=_history()).costly
    assert (dear.run_id, dear.usual_cost, dear.times_usual) == ("dear", "0.100000", 8.0)
    assert dear.share == 0.9412
    assert build_audit("TKT-1", items).costly[0].usual_cost is None  # too few other runs to say


def test_a_run_far_above_its_usual_cost_is_high_cost_even_when_others_cost_more() -> None:
    plan = _spent("plan", "0.900000", agent="plan")
    items = [(plan, [], None), (_spent("dear", "0.300000"), [], None), (_spent("ok", "0.110000"), [], None)]
    assert [c.run_id for c in build_audit("TKT-1", items, history=_history()).costly] == ["plan", "dear"]


def test_a_run_with_no_recorded_cost_is_not_high_cost() -> None:
    assert build_audit("TKT-1", [(_spent("free", "0.000000"), [], None)]).costly == []


def test_a_high_cost_run_says_what_it_paid_for_and_why() -> None:
    first = _spent("r1", "0.010000", output=10, created_at="2026-12-09T09:00:00+00:00", error="lint failed")
    again = _spent("r2", "2.000000", output=21_000, attempt=2, note="split the function")
    audit = build_audit("TKT-1", [(first, [], None), (again, [], None)], history=_history())
    (run,) = audit.costly
    assert run.parts[0].kind == "output"
    assert abs(sum(float(p.cost) for p in run.parts) - 2) < 0.00001  # the parts add up to the billed cost
    reasons = {r.kind: r for r in run.reasons}
    assert set(reasons) == {"repeat_run", "above_usual"}
    assert "21k tokens; its usual run has 1k" in reasons["above_usual"].detail
    assert run.started_after == "build attempt 1 (succeeded): lint failed"
    assert run.note == "split the function"


def test_a_plan_on_opus_is_split_at_its_real_prices() -> None:
    tokens = TokenCounts(input=44, output=51_182, cache_read=1_411_153, cache_write=127_623)
    run = _run("r1").model_copy(update={"model": "claude-opus-5-5", "cost": "2.327031", "tokens": tokens})
    parts = {p.kind: float(p.cost) for p in build_audit("TKT-1", [(run, [], None)]).costly[0].parts}
    assert abs(parts["output"] - 51_182 * 20 / 1e6) < 0.001
    assert abs(parts["cache_write"] - 127_623 * 8 / 1e6) < 0.001
    assert abs(parts["cache_read"] - 1_411_153 * 0.2 / 1e6) < 0.001


def test_transcript_causes_are_priced_and_long_prompts_named() -> None:
    lines = [
        json.dumps({"type": "limo.session", "agent": "build", "model": "claude-haiku-5-5", "session": 1}),
        json.dumps(_turn("m1", "2026-12-09T10:00:00Z", 0, 60_000, [_use("a", "big.log")])),
        json.dumps(_result("a", "x" * 200_000)),
        json.dumps(_turn("m2", "2026-12-09T10:00:10Z", 60_000, 50_000)),
        json.dumps(_turn("m3", "2026-12-09T10:20:10Z", 0, 110_000)),
    ]
    tokens = TokenCounts(input=15, output=150, cache_read=60_000, cache_write=220_000)
    run = _run("r1").model_copy(update={"model": "claude-haiku-5-5", "cost": "0.110000", "tokens": tokens})
    (found,) = build_audit("TKT-1", [(run, [], analyse("r1", lines, top=1000))]).costly
    reasons = {r.kind: r for r in found.reasons}
    assert {"long_prompt", "cache_missed", "big_results"} <= set(reasons)
    assert "2 of 3 turns sent a prompt over 100k tokens" in reasons["long_prompt"].detail
    assert "20 min since the previous turn" in reasons["cache_missed"].detail
    assert found.big_results[0].target == "big.log"
    assert all(float(r.cost) <= float(found.cost) for r in found.reasons if r.cost)
