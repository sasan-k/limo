from pathlib import Path

from fastapi.testclient import TestClient

from limo.config import Settings
from limo.llm.ports import LlmError
from tests.builders import add_cart_project, set_status
from tests.fakes.llm import FakeLlm, final

URL = "/api/projects/shop/board/TKT-1/summary"
BULLETS = "- Planned once, build failed on a type error.\n- Waiting for a human."


def test_summarize_asks_haiku_with_the_ticket_records_and_keeps_the_answer(
    client: TestClient, tmp_path: Path, settings: Settings, llm: FakeLlm
) -> None:
    """Summarize sends the ticket's history (status changes and why) to Haiku with no tools, returns its
    bullets and keeps them as the ticket's latest summary."""
    add_cart_project(client, tmp_path)
    set_status(settings, "shop", "TKT-1", "blocked")
    assert client.get(URL).json() is None
    llm.script = [final(BULLETS)]
    r = client.post(URL)
    assert r.status_code == 200
    body = r.json()
    assert (body["ticket"], body["text"], body["model"]) == ("TKT-1", BULLETS, "claude-haiku-5-5")
    request = llm.requests[-1]
    assert request.model == "claude-haiku-5-5" and request.tools == []
    prompt = request.messages[0]["content"]
    assert "# TKT-1:" in prompt and "todo → blocked" in prompt
    assert client.get(URL).json()["text"] == BULLETS


def test_summarize_failure_is_an_error_and_keeps_no_summary(
    client: TestClient, tmp_path: Path, llm: FakeLlm
) -> None:
    add_cart_project(client, tmp_path)
    llm.fail_with = LlmError("overloaded")
    r = client.post(URL)
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "summary_failed"
    assert client.get(URL).json() is None


def test_summarize_unknown_ticket_is_404(client: TestClient, tmp_path: Path) -> None:
    add_cart_project(client, tmp_path)
    assert client.post("/api/projects/shop/board/TKT-999/summary").status_code == 404
