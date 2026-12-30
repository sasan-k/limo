import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from limo.app import Deps, create_app
from limo.config import Settings
from limo.executor.local import LocalExecutor
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm

os.environ.setdefault("LIMO_RUNNER_ON_START", "false")  # tests step the board themselves

# Tests drive the Messages API fake unless a test picks the claude-cli backend (ADR-14).
os.environ.setdefault("LIMO_AGENT_BACKEND", "api")
# Tests expect one agent run at a time unless a test sets more (multi-repo parts build in parallel).
os.environ.setdefault("LIMO_MAX_CONCURRENT_TICKETS", "1")
# Tests expect one default model for every agent unless a test sets one.
os.environ.setdefault("LIMO_AGENT_MODELS", "{}")
# Tests never read the developer's own Claude settings (ADR-23).
os.environ.setdefault("LIMO_CLAUDE_SETTINGS", "/nonexistent/claude-settings.json")


@pytest.fixture
def llm() -> FakeLlm:
    return FakeLlm()


@pytest.fixture
def settings(tmp_path: Path, request: pytest.FixtureRequest) -> Settings:
    """Test settings; parametrize `settings` indirectly with a dict to override fields."""
    overrides: dict[str, Any] = {
        "verify_stage": True,
        "qa_stage": False,  # tests/test_checks.py turns these on
        "docs_stage": False,
        "triage_feedback": False,
        "runner_tick_s": 600,  # tests step by hand: a tick between two steps would take the second one's work
        **getattr(request, "param", {}),
    }
    # most tests drive the Verify + Close flow (test_review_loop turns it off) and send MR feedback straight
    # to Build (test_feedback_triage turns triage on)
    return Settings(
        data_dir=tmp_path / "data", anthropic_api_key="sk-canary-123", _env_file=None, **overrides
    )


@pytest.fixture
def host() -> FakeHost:
    return FakeHost()


@pytest.fixture
def client(settings: Settings, llm: FakeLlm, host: FakeHost) -> Iterator[TestClient]:
    deps = Deps(executor=LocalExecutor(path_prefix=settings.scripts_dir), llm=llm, host=host)
    with TestClient(create_app(settings, deps)) as c:
        yield c
