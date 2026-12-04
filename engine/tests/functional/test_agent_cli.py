from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from limo.agents.agent_cli import AgentCliChoice, AgentCliRepo, AgentCliSettings
from limo.app import Deps, create_app
from limo.config import Settings
from limo.executor.local import LocalExecutor
from limo.llm.ports import LlmError
from limo.store.db import migrate
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm


def _agent_cli(tmp_path: Path, key: str | None = "sk-canary-123") -> AgentCliSettings:
    db = tmp_path / "state.db"
    migrate(db)
    return AgentCliSettings(AgentCliRepo(db), "login", None if key is None else SecretStr(key))


def test_defaults_to_the_claude_login_and_switches_to_the_api_key(client: TestClient) -> None:
    """The setting starts on the Claude login; switching to the API key is saved and shown."""
    assert client.get("/api/agent-cli").json() == {"cli": "claude", "auth": "login", "api_key_set": True}
    r = client.put("/api/agent-cli", json={"cli": "claude", "auth": "api_key"})
    assert r.status_code == 200
    assert client.get("/api/agent-cli").json()["auth"] == "api_key"


def test_api_key_cannot_be_picked_when_it_is_not_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without ANTHROPIC_API_KEY the API key option is refused with 422 api_key_not_set."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    settings = Settings(data_dir=tmp_path / "data", _env_file=None)
    client = TestClient(create_app(settings, Deps(executor=LocalExecutor(), llm=FakeLlm(), host=FakeHost())))
    assert client.get("/api/agent-cli").json()["api_key_set"] is False
    r = client.put("/api/agent-cli", json={"cli": "claude", "auth": "api_key"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "api_key_not_set"


def test_login_passes_the_login_token_and_never_the_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Login mode passes CLAUDE_CODE_OAUTH_TOKEN and CLAUDE_CONFIG_DIR when set, never the API key."""
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth-canary")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "/cfg")
    expected = {"CLAUDE_CODE_OAUTH_TOKEN": "oauth-canary", "CLAUDE_CONFIG_DIR": "/cfg"}
    assert _agent_cli(tmp_path).auth_env() == expected


def test_api_key_mode_passes_the_key_and_not_the_login_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """API key mode passes ANTHROPIC_API_KEY only, so the CLI cannot fall back to the login."""
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "oauth-canary")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    agent_cli = _agent_cli(tmp_path)
    agent_cli.set(AgentCliChoice(auth="api_key"))
    assert agent_cli.auth_env() == {"ANTHROPIC_API_KEY": "sk-canary-123"}


def test_a_run_fails_clearly_when_the_saved_api_key_is_gone(tmp_path: Path) -> None:
    """API key saved, then the engine restarts without the key: the run fails with a clear LLM error."""
    _agent_cli(tmp_path).set(AgentCliChoice(auth="api_key"))
    with pytest.raises(LlmError, match="ANTHROPIC_API_KEY is not set"):
        _agent_cli(tmp_path, key=None).auth_env()
