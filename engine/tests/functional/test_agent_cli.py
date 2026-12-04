import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from limo.agents.agent_cli import (
    API_KEY_ENV,
    CONFIG_ENV,
    GATEWAY_ENV,
    AgentCliChoice,
    AgentCliRepo,
    AgentCliSettings,
)
from limo.app import Deps, create_app
from limo.config import Settings
from limo.executor.local import LocalExecutor
from limo.llm.ports import LlmError
from limo.store.db import migrate
from tests.fakes.host import FakeHost
from tests.fakes.llm import FakeLlm


@pytest.fixture(autouse=True)
def _no_network_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exact env checks hold on a machine behind a proxy too."""
    for name in CONFIG_ENV + GATEWAY_ENV + API_KEY_ENV:
        monkeypatch.delenv(name, raising=False)


def _agent_cli(tmp_path: Path, key: str | None = "sk-canary-123") -> AgentCliSettings:
    db = tmp_path / "state.db"
    migrate(db)
    secret = None if key is None else SecretStr(key)
    return AgentCliSettings(AgentCliRepo(db), "login", secret, tmp_path / "claude-settings.json")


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


def test_proxy_and_ca_certificates_reach_the_cli_in_both_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Behind a corporate proxy the CLI needs the proxy and CA env, whichever auth is picked."""
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy:3128")
    monkeypatch.setenv("NODE_EXTRA_CA_CERTS", "/certs/corp.pem")
    network = {"HTTPS_PROXY": "http://proxy:3128", "NODE_EXTRA_CA_CERTS": "/certs/corp.pem"}
    agent_cli = _agent_cli(tmp_path)
    assert network.items() <= agent_cli.auth_env().items()
    agent_cli.set(AgentCliChoice(auth="api_key"))
    assert network.items() <= agent_cli.auth_env().items()


def test_the_gateway_in_claudes_settings_env_reaches_the_cli(tmp_path: Path) -> None:
    """A company gateway set in Claude's settings `env` (base URL, betas off) reaches the CLI, which runs
    without setting sources; the rest of that block does not."""
    env = {"ANTHROPIC_BASE_URL": "https://llm.corp.test", "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1"}
    settings_file = tmp_path / "claude-settings.json"
    settings_file.write_text(json.dumps({"env": env | {"CLAUDE_CODE_EFFORT_LEVEL": "medium"}}))
    agent_cli = _agent_cli(tmp_path)
    assert agent_cli.auth_env() == env
    agent_cli.set(AgentCliChoice(auth="api_key"))
    assert agent_cli.auth_env() == env | {"ANTHROPIC_API_KEY": "sk-canary-123"}


def test_an_api_key_in_claudes_settings_env_counts_as_set(tmp_path: Path) -> None:
    """With no key for the engine, a key in Claude's settings `env` still allows API key auth."""
    (tmp_path / "claude-settings.json").write_text(json.dumps({"env": {"ANTHROPIC_AUTH_TOKEN": "gw-token"}}))
    agent_cli = _agent_cli(tmp_path, key=None)
    assert agent_cli.view().api_key_set is True
    agent_cli.set(AgentCliChoice(auth="api_key"))
    assert agent_cli.auth_env() == {"ANTHROPIC_AUTH_TOKEN": "gw-token"}
