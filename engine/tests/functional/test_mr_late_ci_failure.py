"""A pipeline that fails after a check saw it running is still acted on: a fix pass, not an MR stuck in
review with no review ask (the head used to count as checked while its pipeline ran)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from limo.config import Settings
from tests.builders import get_status
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm
from tests.functional.test_mr_catch_up import CI, POLL, _ship

NO_VERIFY = pytest.mark.parametrize("settings", [{"verify_stage": False}], indirect=True)


@NO_VERIFY
def test_a_pipeline_that_fails_after_a_check_saw_it_running_sends_the_ticket_to_build(
    client: TestClient, llm: FakeLlm, settings: Settings, host: FakeHost, tmp_path: Path
) -> None:
    _ship(client, llm, settings, tmp_path, CI)
    host.mrs[1].ci = "running"
    client.post(POLL)
    assert get_status(settings, "shop", "TKT-1") == "review"
    host.mrs[1].ci = "failed"
    client.post(POLL)
    assert get_status(settings, "shop", "TKT-1") == "planned"  # Build fixes the pipeline
    assert not any("please review" in n.body for n in host.mrs[1].notes)
