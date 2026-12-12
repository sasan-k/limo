"""A review fix pass that changes no code: its answers still ask the reviewers to check them (once per streak
of such rounds, so a reviewer bot cannot loop), and each ❓ item it could not settle waits in the Inbox."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from limo.runner.shipping import questions
from tests.builders import add_cart_project, set_status, wait_run
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm, final, tool_use

STEP = "/api/projects/shop/step"
POLL = "/api/projects/shop/poll"
NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)
QUESTION = "❓ 2. open a follow-up ticket → the agent cannot create tickets: please open one"


def _answers_only(client: TestClient, llm: FakeLlm, host: FakeHost, k: int, comment: str) -> None:
    """Ann comments; the fix pass writes only answers (no code change) and is shipped."""
    host.request_changes(1, comment, author="ann")
    client.post(POLL)
    report = f"work/reports/TKT-1-build-review-{k}.md"
    answers = f"✅ 1. still fixed → no change needed · proof: tests pass\n{QUESTION}\n"
    built = tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]})
    llm.script = [tool_use("write_file", {"path": report, "content": answers}), built, final()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    client.post(STEP)
    client.post(POLL)


@NO_VERIFY
def test_answers_with_no_code_change_ask_the_reviewers_once_and_questions_go_to_the_inbox(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "planned")
    llm.script = [tool_use("run_command", {"argv": ["fx", "set", "work", "TKT-1", "status=built"]}), final()]
    wait_run(client, client.post(STEP).json()["run"]["id"])
    client.post(STEP)  # shipped: MR !1 opens and the reviewers are asked
    assert client.put("/api/projects/shop/repos/shop/reviewers", json={"reviewers": ["rev"]}).is_success

    _answers_only(client, llm, host, 1, "Is the cooldown still fixed?")
    asks = [n.body for n in host.mrs[1].notes if "please review again" in n.body]
    assert len(asks) == 1 and "changed no code" in asks[0] and "open a follow-up ticket" in asks[0]
    todos = [i for i in client.get("/api/inbox").json() if i["kind"] == "todo"]
    mr_url = client.get("/api/projects/shop/board/TKT-1").json()["ticket"]["mr"]["url"]
    assert [(t["ticket"], t["link"]) for t in todos] == [("TKT-1", mr_url)]
    assert todos[0]["reason"].startswith("2. open a follow-up ticket")

    _answers_only(
        client, llm, host, 2, "Still fixed after the merge?"
    )  # a second answers-only round in a row
    assert len([n for n in host.mrs[1].notes if "please review again" in n.body]) == 1  # not asked again
    assert any("answers (no code change)" in n.body for n in host.mrs[1].notes)
    assert len([i for i in client.get("/api/inbox").json() if i["kind"] == "todo"]) == 1  # the same ❓ once
    log = [line["text"] for line in client.get("/api/projects/shop/board/TKT-1").json()["merge_log"]]
    assert any("Asked to check the answers of round 1" in t for t in log)


def test_questions_are_the_items_marked_with_a_question_mark() -> None:
    text = "✅ 1. a → done ❓ 2. b → who\nopens it? ❓ 3. c → title\n\nPre-review gate ❓ not this"
    assert questions(text) == ["2. b → who opens it?", "3. c → title", "not this"]
    engine = "❓ 1. ask for approval → MR metadata; the engine handles re-review ❓ 2. scope? → which one"
    assert questions(engine) == ["2. scope? → which one"]  # Limo does what the engine handles
