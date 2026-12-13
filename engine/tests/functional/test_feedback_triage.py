"""New MR feedback (reviewer comments, a red pipeline) goes to the resolver before any fix pass: it decides
what the feedback needs (a fix pass with its note, an answer on the MR, the failed jobs run again, a person)
and, when confident, the model Build runs with next, up or down, over a human's pick too."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.hosts.ports import LIMO_MARK, ReviewComment
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, resolver_responder, tool_use

STEP = "/api/projects/shop/step"
POLL = "/api/projects/shop/poll"
MODEL = "/api/projects/shop/tickets/TKT-1/build-model"
TRIAGE = pytest.mark.parametrize(
    "settings", [{"verify_stage": False, "triage_feedback": True}], indirect=True
)


def _in_review(client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path) -> None:
    """TKT-1 is built and its MR is open, waiting on its reviewers."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [
        tool_use("write_file", {"path": "src/cart.py", "content": "def total() -> int:\n    return 1\n"}),
        tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]}),
        final(),
    ]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    assert client.post(STEP).json()["reason"] == "shipped"
    assert get_status(settings, "shop", "TKT-1") == "review"


def _decides(settings: Settings, llm: FakeLlm, action: dict[str, Any] | None) -> None:
    """The resolver's answer: this action (None: no valid action); every other agent ends at once."""
    text = "No decision." if action is None else f"```json\n{json.dumps(action)}\n```"
    llm.responder = resolver_responder(settings.skills_dir, text)


def _triage(client: TestClient) -> dict[str, Any]:
    """The next step starts the triage (not a fix pass); the one after applies its decision."""
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("resolver", "incident=1 feedback")
    wait_run(client, run["id"])
    applied: dict[str, Any] = client.post(STEP).json()
    return applied


def _comment(client: TestClient, host: FakeHost, body: str) -> None:
    host.mrs[1].comments.append(ReviewComment("c1", body, "proxima"))
    result = client.post(POLL).json()
    assert result["commented"] == ["TKT-1"]


@TRIAGE
def test_a_review_comment_is_triaged_and_the_fix_pass_gets_the_note_and_the_model_picked(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "total() must handle an empty cart")
    note = "Return 0 for an empty cart in src/cart.py total(); add a test for it."
    why = "Haiku stopped on cart logic before: Opus"
    _decides(
        settings,
        llm,
        {"type": "retry", "stage": "build", "note": note, "model": "claude-opus-5-5", "why": why},
    )
    assert _triage(client)["reason"] == "resolved"
    model = client.get("/api/projects/shop/board/TKT-1").json()["build_model"]
    assert (model["model"], model["source"], model["reason"]) == ("claude-opus-5-5", "resolver", why)
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"], run["model"]) == ("build", "review=1", "claude-opus-5-5")
    assert note in run["note"] and "empty cart" in run["note"].split(note)[-1]  # the comment comes with it


@TRIAGE
def test_feedback_that_needs_no_code_is_answered_on_the_mr_and_the_ticket_is_back_in_review(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Why is total() an int and not a Decimal?")
    answer = "Prices are kept in cents (context/data.md), so an int is exact."
    _decides(settings, llm, {"type": "reply", "body": answer, "why": "a question, not a change"})
    assert _triage(client)["reason"] == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "review"
    last = host.mrs[1].notes[-1].body
    assert last.startswith(LIMO_MARK) and "@proxima" in last and answer in last
    run = client.post(STEP).json()["run"]
    assert run is None or run["ticket"] != "TKT-1"  # no fix pass


@TRIAGE
def test_a_red_pipeline_the_resolver_calls_flaky_runs_again_and_green_goes_back_to_review(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    host.mrs[1].ci, host.mrs[1].ci_failed = "failed", ("acceptance — test timed out after 20m0s",)
    assert client.post(POLL).json()["triage"] == ["TKT-1"]
    _decides(settings, llm, {"type": "rerun-ci", "why": "the job timed out; nothing in the change is slow"})
    assert _triage(client)["reason"] == "resolved"
    assert [c for c in host.calls if c[0] == "retry_pipeline"] == [("retry_pipeline", 1)]
    run = client.post(STEP).json()["run"]
    assert run is None or run["ticket"] != "TKT-1"  # held while the jobs run again
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "review"


@TRIAGE
def test_a_triage_with_no_decision_lets_the_fix_pass_run_as_it_came(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Rename total to grand_total")
    _decides(settings, llm, None)
    assert _triage(client)["reason"] == "resolved"
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=1")


@TRIAGE
def test_the_resolver_may_replace_a_human_pick_of_the_build_model(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    assert client.put(MODEL, json={"model": "claude-opus-5-5"}).status_code == 200
    _comment(client, host, "Fix the typo in the docstring")
    why = "a one-word docstring typo: Haiku"
    _decides(
        settings,
        llm,
        {"type": "fix", "note": "Fix the docstring typo.", "model": "claude-haiku-5-5", "why": why},
    )
    assert _triage(client)["reason"] == "resolved"
    model = client.get("/api/projects/shop/board/TKT-1").json()["build_model"]
    assert (model["model"], model["source"]) == ("claude-haiku-5-5", "resolver")
    run = client.post(STEP).json()["run"]
    assert (run["args"], run["model"]) == ("review=1", "claude-haiku-5-5")


@TRIAGE
def test_a_model_the_build_cannot_run_with_is_not_applied(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Rename total to grand_total")
    _decides(settings, llm, {"type": "retry", "stage": "build", "model": "gpt-9", "why": "x"})
    assert _triage(client)["reason"] == "needs_human"
    assert client.get("/api/projects/shop/board/TKT-1").json()["build_model"]["source"] != "resolver"


@TRIAGE
def test_a_triage_does_not_count_toward_the_resolver_limit(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Rename total to grand_total")
    _decides(settings, llm, {"type": "retry", "stage": "build", "why": "a rename"})
    _triage(client)
    incidents = client.get("/api/projects/shop/incidents").json()
    assert [(i["trigger"], i["status"]) for i in incidents] == [("feedback", "resolved")]


@pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)
def test_with_triage_off_feedback_goes_straight_to_build(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Rename total to grand_total")
    run = client.post(STEP).json()["run"]
    assert (run["agent"], run["args"]) == ("build", "review=1")
