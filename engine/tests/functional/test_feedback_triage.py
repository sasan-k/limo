"""New MR feedback (reviewer comments, a red pipeline) is triaged before any fix pass, cheapest first: a rule
(an infra failure in the job log: the failed jobs again, no model), else the triage judge (Sonnet, one call,
no tools), else the resolver (Opus) when the judge is not confident. The decision: a fix pass with a note, an
answer on the MR, the failed jobs again, a person; and the model the next build runs with, up or down."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.hosts.ports import LIMO_MARK, ReviewComment
from limo.incidents.models import IncidentRow
from limo.incidents.repo import IncidentRepo
from limo.llm.ports import LlmRequest, LlmResponse
from limo.projects.repo import ProjectRepo
from tests.builders import add_cart_project, get_status, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

STEP = "/api/projects/shop/step"
POLL = "/api/projects/shop/poll"
MODEL = "/api/projects/shop/tickets/TKT-1/build-model"
TRIAGE = pytest.mark.parametrize(
    "settings", [{"verify_stage": False, "triage_feedback": True}], indirect=True
)
TIMED_OUT = "acceptance — ERROR: Job failed: execution took longer than 20m0s, timed out"


class Minds:
    """What the judge and the resolver answer (None: no valid action); every other agent ends at once."""

    def __init__(self, settings: Settings, llm: FakeLlm) -> None:
        self.judge: dict[str, Any] | None = None
        self.resolver: dict[str, Any] | None = None
        self.asked: list[str] = []
        prompts = {a: (settings.skills_dir / a / "SKILL.md").read_text() for a in ("triage", "resolver")}

        def respond(request: LlmRequest) -> LlmResponse:
            for agent, prompt in prompts.items():
                if request.system == prompt:
                    self.asked.append(agent)
                    action = self.judge if agent == "triage" else self.resolver
                    return final("No decision." if action is None else f"```json\n{json.dumps(action)}\n```")
            return final()

        llm.responder = respond


def _in_review(client: TestClient, llm: FakeLlm, settings: Settings, tmp_path: Path) -> Minds:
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
    return Minds(settings, llm)


def _run(client: TestClient, agent: str, args: str | None = None) -> dict[str, Any]:
    """The next step starts this agent's run on TKT-1; it is waited for."""
    run: dict[str, Any] = client.post(STEP).json()["run"]
    assert run["agent"] == agent and (args is None or run["args"] == args), run
    wait_run(client, run["id"])
    return run


def _judged(client: TestClient, k: int = 1) -> str:
    """The judge runs; the next step applies its decision or hands the incident to the resolver."""
    _run(client, "triage", f"incident={k}")
    step = client.post(STEP).json()
    if step["run"] is not None and step["run"]["agent"] == "resolver":
        assert step["run"]["args"] == f"incident={k} feedback"
        wait_run(client, step["run"]["id"])
        return str(client.post(STEP).json()["reason"])
    return str(step["reason"])


def _comment(client: TestClient, host: FakeHost, body: str, cid: str = "c1") -> None:
    host.mrs[1].comments.append(ReviewComment(cid, body, "proxima"))
    assert client.post(POLL).json()["triage"] == ["TKT-1"]


def _no_run_of_tkt1(client: TestClient) -> bool:
    run = client.post(STEP).json()["run"]
    return run is None or run["ticket"] != "TKT-1"


def _model(client: TestClient) -> dict[str, Any]:
    found: dict[str, Any] = client.get("/api/projects/shop/board/TKT-1").json()["build_model"]
    return found


def _retry(note: str, confidence: str = "high", **more: str) -> dict[str, Any]:
    return {"type": "retry", "stage": "build", "note": note, "confidence": confidence, "why": "x", **more}


@TRIAGE
def test_a_confident_judge_sends_the_fix_pass_its_note_and_model_with_no_resolver(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "total() must handle an empty cart")
    note = "Return 0 for an empty cart in src/cart.py total(); add a test for it."
    minds.judge = _retry(note, model="claude-opus-5-5", why="cart logic across layers: Opus")
    assert _judged(client) == "resolved"
    assert minds.asked == ["triage"]  # Opus never ran
    model = _model(client)
    assert (model["model"], model["source"], model["reason"]) == (
        "claude-opus-5-5",
        "resolver",
        "cart logic across layers: Opus",
    )
    run = _run(client, "build", "review=1")
    assert run["model"] == "claude-opus-5-5"
    assert note in run["note"] and "empty cart" in run["note"].split(note)[-1]  # the comment comes with it


@TRIAGE
def test_the_judge_runs_on_sonnet_with_the_whole_incident_and_no_tools(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Rename total to grand_total")
    minds.judge = _retry("Rename.")
    run = _run(client, "triage", "incident=1")
    assert run["model"] == settings.agent_models.get("triage", settings.default_model)
    request = next(r for r in llm.requests if r.system.startswith("---\nname: factory-triage"))
    assert request.tools == []
    task = json.dumps(request.messages)
    assert "Rename total to grand_total" in task and "build model now" in task


@TRIAGE
def test_a_confident_reply_answers_on_the_mr_and_the_ticket_is_back_in_review(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Why is total() an int and not a Decimal?")
    answer = "Prices are kept in cents (context/data.md), so an int is exact."
    minds.judge = {"type": "reply", "body": answer, "confidence": "high", "why": "a question"}
    assert _judged(client) == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "review"
    last = host.mrs[1].notes[-1].body
    assert last.startswith(LIMO_MARK) and "@proxima" in last and answer in last
    assert _no_run_of_tkt1(client)  # no fix pass


@TRIAGE
def test_an_unsure_judge_hands_over_to_the_resolver_which_decides(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Is this what product wanted for empty carts?")
    minds.judge = {"type": "reply", "body": "Maybe.", "confidence": "low", "why": "unsure"}
    minds.resolver = {"type": "reply", "body": "Yes: RQ-1 scenario 3 says 0.", "why": "the scenario says so"}
    assert _judged(client) == "resolved"
    assert minds.asked == ["triage", "resolver"]
    assert "RQ-1 scenario 3" in host.mrs[1].notes[-1].body


@TRIAGE
def test_an_infra_failure_in_the_job_log_runs_the_jobs_again_with_no_model(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    host.mrs[1].ci, host.mrs[1].ci_failed = "failed", (TIMED_OUT,)
    assert client.post(POLL).json()["triage"] == ["TKT-1"]
    assert [c for c in host.calls if c[0] == "retry_pipeline"] == [("retry_pipeline", 1)]
    assert _no_run_of_tkt1(client)  # held while the jobs run again
    assert minds.asked == []
    incidents = client.get("/api/projects/shop/incidents").json()
    assert json.loads(incidents[0]["action"])["by"] == "rule"
    audit = client.get("/api/projects/shop/resolver-audit?ticket=TKT-1").json()
    assert audit[0]["decided_by"] == "rule" and "(a rule, no model)" in audit[0]["outcome_text"]
    host.mrs[1].ci = "success"
    assert client.post(POLL).json()["unparked"] == ["TKT-1"]
    assert get_status(settings, "shop", "TKT-1") == "review"


@TRIAGE
def test_a_red_pipeline_on_the_change_goes_to_the_judge(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    host.mrs[1].ci, host.mrs[1].ci_failed = "failed", ("test — AssertionError: total() == 1, expected 0",)
    assert client.post(POLL).json()["triage"] == ["TKT-1"]
    assert not any(c[0] == "retry_pipeline" for c in host.calls)
    minds.judge = _retry("Fix total().")
    assert _judged(client) == "resolved"
    _run(client, "build", "review=1")


@TRIAGE
def test_no_decision_from_either_lets_the_fix_pass_run_as_it_came(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Rename total to grand_total")
    assert _judged(client) == "resolved"
    _run(client, "build", "review=1")


@TRIAGE
def test_a_pass_that_stalled_moves_the_next_one_up_a_tier_by_rule(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """The judge names no model; the last fix pass on Haiku (the plan's low pick) changed nothing: Sonnet."""
    minds = _in_review(client, llm, settings, tmp_path)
    assert client.put(MODEL, json={"model": "claude-haiku-5-5"}).status_code == 200
    _comment(client, host, "Rename total to grand_total")
    minds.judge = _retry("Rename.")
    assert _judged(client) == "resolved"
    _run(client, "build", "review=1")  # ends without moving the ticket
    assert get_status(settings, "shop", "TKT-1") == "planned"
    _comment(client, host, "Still called total", "c2")
    assert _judged(client, 2) == "resolved"
    model = _model(client)
    assert (model["model"], model["source"]) == ("claude-sonnet-5", "resolver")
    assert "stalled" in model["reason"]
    audit = client.get("/api/projects/shop/resolver-audit?ticket=TKT-1").json()
    assert [(e["k"], e["decided_by"], e["came_back"]) for e in audit] == [
        (2, "triage", False),
        (1, "triage", True),
    ]


@TRIAGE
def test_the_judge_may_replace_a_human_pick_of_the_build_model(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    assert client.put(MODEL, json={"model": "claude-opus-5-5"}).status_code == 200
    _comment(client, host, "Fix the typo in the docstring")
    minds.judge = {"type": "fix", "note": "Fix the docstring typo.", "model": "claude-haiku-5-5"}
    minds.judge |= {"confidence": "high", "why": "a one-word typo: Haiku"}
    assert _judged(client) == "resolved"
    assert (_model(client)["model"], _model(client)["source"]) == ("claude-haiku-5-5", "resolver")
    assert _run(client, "build", "review=1")["model"] == "claude-haiku-5-5"


@TRIAGE
def test_a_model_the_build_cannot_run_with_goes_to_the_resolver_then_a_person(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Rename total to grand_total")
    minds.judge = minds.resolver = _retry("Rename.", model="gpt-9")
    assert _judged(client) == "needs_human"
    assert _model(client)["source"] != "resolver"


@TRIAGE
def test_a_triage_does_not_count_toward_the_resolver_limit(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    _comment(client, host, "Rename total to grand_total")
    minds.judge = _retry("Rename.", confidence="low")
    minds.resolver = {"type": "retry", "stage": "build", "why": "a rename"}
    _judged(client)
    incidents = client.get("/api/projects/shop/incidents").json()
    assert [(i["trigger"], i["status"]) for i in incidents] == [("feedback", "resolved")]


@pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)
def test_with_triage_off_feedback_goes_straight_to_build(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _in_review(client, llm, settings, tmp_path)
    host.mrs[1].comments.append(ReviewComment("c1", "Rename total to grand_total", "proxima"))
    assert client.post(POLL).json()["commented"] == ["TKT-1"]
    _run(client, "build", "review=1")


QUESTION = "❓ 2. second failure → the log tail shows one of 2: could the full job log be shared?"


def _fix_pass_asks(client: TestClient, llm: FakeLlm, host: FakeHost, minds: Minds) -> None:
    """A comment, triaged to a fix pass, which answers with a ❓ item and is shipped (reviewers asked)."""
    _comment(client, host, "Fix the failing acceptance scenarios")
    minds.judge = _retry("Fix them.")
    assert _judged(client) == "resolved"
    answers = f"✅ 1. reserved slug → fixed · proof: tests pass\n{QUESTION}\n"
    built = tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]})
    write = tool_use("write_file", {"path": "work/reports/TKT-1-build-review-1.md", "content": answers})
    llm.responder, llm.script = None, [write, built, final()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    client.post(STEP)  # shipped: the reviewers are asked with the answers; the ❓ goes to the resolver


def _todos(client: TestClient) -> list[dict[str, Any]]:
    return [i for i in client.get("/api/inbox").json() if i["kind"] == "todo"]


@TRIAGE
def test_a_fix_pass_question_goes_to_the_resolver_which_answers_it_with_a_fix_pass(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    _fix_pass_asks(client, llm, host, minds)
    assert _todos(client) == []  # not you, not yet
    minds = Minds(settings, llm)
    note = (
        "The second failure: features/roles.feature:30 lookup role → KeyError 'lookup'. Add the lookup role."
    )
    minds.resolver = {"type": "fix", "note": note, "why": "the job's failures name it"}
    run = _run(client, "resolver", "incident=2")
    assert run["agent"] == "resolver"
    assert client.post(STEP).json()["reason"] == "resolved"
    bundle = (settings.workspaces_dir / "shop" / "work/incidents/TKT-1-2.md").read_text()
    assert "could the full job log be shared?" in bundle and "## The MR on the code host now" in bundle
    assert "- worktree: 0 uncommitted file(s) · 0 local commit(s) not pushed" in bundle  # what is on no MR
    assert get_status(settings, "shop", "TKT-1") == "planned"
    fix = _run(client, "build")
    assert fix["args"].startswith("review=") and note in fix["note"]
    assert _todos(client) == []


@TRIAGE
def test_a_question_the_resolver_cannot_answer_reaches_you_as_an_escalation(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    _fix_pass_asks(client, llm, host, minds)
    Minds(settings, llm)  # the resolver gives no decision
    _run(client, "resolver", "incident=2")
    assert client.post(STEP).json()["reason"] == "needs_human"
    escalations = [i for i in client.get("/api/inbox").json() if i["kind"] == "escalation"]
    assert [e["ticket"] for e in escalations] == ["TKT-1"]
    assert "could the full job log be shared?" in (escalations[0]["detail"] or escalations[0]["reason"])


@TRIAGE
def test_a_question_that_needs_nothing_is_dismissed(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    _fix_pass_asks(client, llm, host, minds)
    minds = Minds(settings, llm)
    minds.resolver = {"type": "dismiss", "why": "the pipeline passed since: both failures are gone"}
    _run(client, "resolver", "incident=2")
    assert client.post(STEP).json()["reason"] == "resolved"
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert client.get("/api/inbox").json() == []


@TRIAGE
def test_a_reviewer_who_judges_it_good_but_does_not_approve_is_asked_plainly(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """Proxima: "Looks good to merge, but this comment won't approve it. Post @proxima review and approve."
    The judge asks for the approval itself: a comment with only that ask, the ticket stays in review."""
    minds = _in_review(client, llm, settings, tmp_path)
    _comment(
        client, host, "Looks good to merge, but this won't approve it: post `@proxima review and approve`."
    )
    minds.judge = {"type": "ask-approval", "confidence": "high", "why": "no blocking findings"}
    assert _judged(client) == "resolved"
    assert host.mrs[1].notes[-1].body == f"{LIMO_MARK}\n@proxima review and approve"
    assert get_status(settings, "shop", "TKT-1") == "review"
    assert _no_run_of_tkt1(client)  # no fix pass


def _quiet_checks(client: TestClient, n: int) -> None:
    for _ in range(n):
        client.post(POLL)


@TRIAGE
def test_two_checks_with_nothing_new_hand_the_mr_to_the_resolver_which_asks_for_approval(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """Green, no comment, no approval: two checks in a row with nothing new and the resolver reads the history
    (the merge log in its bundle) and moves it: a plain approval ask."""
    minds = _in_review(client, llm, settings, tmp_path)
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["proxima"]}).is_success
    host.mrs[1].ci = "success"
    _quiet_checks(client, 1)
    assert _no_run_of_tkt1(client)  # one quiet check: not yet
    _quiet_checks(client, 1)
    minds.resolver = {"type": "ask-approval", "why": "green, nothing to fix, and not approved"}
    run = _run(client, "resolver")
    assert client.post(STEP).json()["reason"] == "resolved"
    bundle = (
        settings.workspaces_dir / "shop" / f"work/incidents/TKT-1-{run['args'].split('=')[1]}.md"
    ).read_text()
    assert (
        "- trigger: stalled" in bundle and "## The merge log, newest first" in bundle and "[check]" in bundle
    )
    assert host.mrs[1].notes[-1].body.endswith("@proxima review and approve")
    log = [e["text"] for e in client.get("/api/projects/shop/board/TKT-1").json()["merge_log"]]
    assert any(t.startswith("Nothing new for 2 checks in a row: handed to the resolver (try 1)") for t in log)


def _watch(client: TestClient) -> str:
    watch: str = client.get("/api/projects/shop/board/TKT-1").json()["resolver_watch"]
    return watch


@TRIAGE
def test_every_check_of_a_quiet_mr_says_why_the_resolver_has_it_or_not(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """The ticket shows, after every check, what that check decided about the resolver; the engine log has
    the same line."""
    _in_review(client, llm, settings, tmp_path)
    host.mrs[1].ci = "success"
    assert client.put("/api/triage", json={"enabled": False}).is_success
    _quiet_checks(client, 1)
    assert _watch(client) == "Not handed: triage is off (Settings › Agents › Triage)"
    assert client.put("/api/triage", json={"enabled": True}).is_success
    _quiet_checks(client, 1)
    assert _watch(client).startswith("Handed to the resolver (try 1): incident #1")
    _quiet_checks(client, 1)  # no runner step in between
    assert _watch(client).endswith(
        "its resolver run has not started (the runner is off or busy with another run)"
    )
    _run(client, "resolver")
    _quiet_checks(client, 1)
    assert _watch(client).endswith("ended (succeeded): the next runner step applies it")
    client.post(STEP)  # no decision: closed with nothing done
    _quiet_checks(client, 1)  # still quiet: the same stuck state, handed again
    assert _watch(client).startswith("Handed to the resolver (try 2): incident #2")
    log = (settings.data_dir / "engine.log").read_text()
    assert "TKT-1 MR !1 check: Nothing to do" in log and "resolver: Not handed: triage is off" in log


@TRIAGE
def test_a_ticket_whose_incident_numbers_have_a_gap_still_gets_a_new_incident(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """TKT-46: migration 051 removed incidents with a duplicate number, leaving a gap; the next number was the
    count + 1, a number in use, so every stall hand-over was refused ("another engine opened it first")."""
    _in_review(client, llm, settings, tmp_path)
    host.mrs[1].ci = "success"
    shop = ProjectRepo(settings.db_path).get_by_name("shop")
    assert shop is not None
    project = shop.id
    IncidentRepo(settings.db_path).add(
        project, IncidentRow("old", "TKT-1", 2, "blocked", "resolved", None, None, None)
    )  # one incident, numbered 2: #1 is the gap
    _quiet_checks(client, 2)
    assert _watch(client).startswith("Handed to the resolver (try 1): incident #3")


PROXIMA = "group_72324_bot_096f5469"  # the bot's login; it answers to @proxima


@pytest.mark.parametrize(
    "settings", [{"verify_stage": False, "triage_feedback": True, "review_round_limit": 1}], indirect=True
)
def test_past_the_round_limit_a_quiet_mr_gets_the_approval_ask_the_reviewer_named(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """TKT-46: the reviewer bot's verdict ("looks good, but this won't approve it: post `@proxima review and
    approve`") came past the round limit, so Limo read it and held it for a person; every check after said
    "Nothing to do: waiting for approval". Two such checks hand the MR to the resolver, which reads that
    comment on the host and posts exactly the ask it names, to the handle it names (not the bot's login)."""
    minds = _in_review(client, llm, settings, tmp_path)
    reports = settings.workspaces_dir / "shop" / "work" / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "TKT-1-review-1.md").write_text("- @ann: rename total()\n")  # its one round, fixed
    host.mrs[1].ci = "success"
    verdict = (
        "Looks good to merge, but this comment won't approve it either. To get the approval, post a new"
        " comment whose only text is `@proxima review and approve`."
    )
    host.mrs[1].comments.append(ReviewComment("c9", verdict, PROXIMA))
    assert client.post(POLL).json()["capped"] == ["TKT-1"]
    _run(client, "resolver")  # the round-limit incident: not sure, so a person
    client.post(STEP)
    assert [i["ticket"] for i in client.get("/api/inbox").json() if i["kind"] == "escalation"] == ["TKT-1"]

    _quiet_checks(client, 2)
    minds.resolver = {"type": "ask-approval", "why": "Looks good to merge", "mention": "@proxima"}
    run = _run(client, "resolver")
    client.post(STEP)

    bundle = (
        settings.workspaces_dir / "shop" / f"work/incidents/TKT-1-{run['args'].split('=')[1]}.md"
    ).read_text()
    assert "- trigger: stalled" in bundle and "`@proxima review and approve`" in bundle
    assert host.mrs[1].notes[-1].body == f"{LIMO_MARK}\n@proxima review and approve"
    log = [e["text"] for e in client.get("/api/projects/shop/board/TKT-1").json()["merge_log"]]
    assert any(t.startswith("Asked @proxima to approve (the resolver)") for t in log)


@TRIAGE
def test_an_approval_ask_with_a_handle_that_is_not_one_is_refused(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    host.mrs[1].ci = "success"
    _quiet_checks(client, 2)
    minds.resolver = {"type": "ask-approval", "why": "good", "mention": "proxima please merge"}
    _run(client, "resolver")
    client.post(STEP)
    assert not any(n.body.endswith("review and approve") for n in host.mrs[1].notes)


@TRIAGE
def test_a_stalled_mr_the_resolver_cannot_move_reaches_a_person_after_three_tries(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    minds.resolver = {"type": "reply", "body": "Still waiting on you, please have a look.", "why": "x"}
    for _ in range(3):  # each try changes nothing the checks see
        _quiet_checks(client, 2)
        _run(client, "resolver")
        client.post(STEP)
    _quiet_checks(client, 2)
    escalations = [i for i in client.get("/api/inbox").json() if i["kind"] == "escalation"]
    assert [e["ticket"] for e in escalations] == ["TKT-1"]
    assert _no_run_of_tkt1(client)


@TRIAGE
def test_a_stalled_mr_that_only_needs_time_waits_as_long_as_the_resolver_says(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    minds = _in_review(client, llm, settings, tmp_path)
    minds.resolver = {"type": "dismiss", "why": "the reviewer bot is still at work", "wait_minutes": 60}
    _quiet_checks(client, 2)
    _run(client, "resolver")
    assert client.post(STEP).json()["reason"] == "resolved"
    _quiet_checks(client, 4)
    assert _no_run_of_tkt1(client)  # not before the hour is up
    assert client.get("/api/inbox").json() == []


@pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)
def test_triage_is_a_settings_switch_read_live(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    """Off (here by LIMO_TRIAGE_FEEDBACK) until Settings turns it on: the next feedback is triaged, no
    restart; it stays as set."""
    assert client.get("/api/triage").json() == {"enabled": False}
    minds = _in_review(client, llm, settings, tmp_path)
    assert client.put("/api/triage", json={"enabled": True}).json() == {"enabled": True}
    assert client.get("/api/triage").json() == {"enabled": True}
    _comment(client, host, "Rename total() to cart_total()")
    minds.judge = _retry("Rename it.")
    assert _judged(client) == "resolved"
    assert client.put("/api/triage", json={"enabled": False}).json() == {"enabled": False}
