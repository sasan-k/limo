import json
from pathlib import Path

import httpx
import pytest
import respx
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


def test_models_are_built_in_until_fetched(client: TestClient) -> None:
    """Before a refresh the model list is the built-in Claude list."""
    body = client.get("/api/models").json()
    assert body["source"] == "built-in"
    assert "claude-opus-5-5" in [m["id"] for m in body["models"]]


@respx.mock
def test_refresh_lists_the_gateways_models_with_the_clis_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refresh calls the gateway's /v1/models (paged) with the key and custom headers, keeps the list, and an
    agent can be set to a gateway model id."""
    gateway = {"ANTHROPIC_BASE_URL": "https://llm.corp.test/", "ANTHROPIC_CUSTOM_HEADERS": "X-Team: limo"}
    (tmp_path / "claude-settings.json").write_text(json.dumps({"env": gateway}))
    monkeypatch.setenv("LIMO_CLAUDE_SETTINGS", str(tmp_path / "claude-settings.json"))
    pages = [
        {
            "data": [{"id": "claude-sonnet-4-5", "display_name": "Sonnet 4.5"}],
            "has_more": True,
            "last_id": "p1",
        },
        {"data": [{"id": "anthropic/claude-opus-4:1"}], "has_more": False},
    ]
    route = respx.get("https://llm.corp.test/v1/models").mock(
        side_effect=[httpx.Response(200, json=page) for page in pages]
    )
    settings = Settings(data_dir=tmp_path / "data", anthropic_api_key="sk-canary-123", _env_file=None)
    client = TestClient(create_app(settings, Deps(executor=LocalExecutor(), llm=FakeLlm(), host=FakeHost())))
    body = client.post("/api/models/refresh").json()
    assert body["source"] == "fetched"
    assert body["base_url"] == "https://llm.corp.test"
    assert body["models"] == [
        {"id": "claude-sonnet-4-5", "label": "Sonnet 4.5"},
        {"id": "anthropic/claude-opus-4:1", "label": "anthropic/claude-opus-4:1"},
    ]
    sent = route.calls[0].request.headers
    assert sent["x-api-key"] == "sk-canary-123"
    assert sent["x-team"] == "limo"
    assert route.calls[1].request.url.params["after_id"] == "p1"
    assert client.get("/api/models").json() == body
    assert (
        client.put("/api/agents/build/model", json={"model": "anthropic/claude-opus-4:1"}).status_code == 200
    )


@respx.mock
def test_a_failed_refresh_says_why_and_keeps_the_old_list(client: TestClient) -> None:
    """A gateway error is a 502 models_fetch_failed with its status; the list stays as it was."""
    respx.get("https://api.anthropic.com/v1/models").mock(return_value=httpx.Response(403, text="forbidden"))
    r = client.post("/api/models/refresh")
    assert r.status_code == 502
    assert r.json()["error"]["code"] == "models_fetch_failed"
    assert "HTTP 403" in r.json()["error"]["message"]
    assert client.get("/api/models").json()["source"] == "built-in"


@pytest.mark.parametrize(
    "reply",
    [
        {"models": [{"name": "gpt-x"}, {"model": "claude-x"}]},
        ["gpt-x", "claude-x"],
        {"object": "list", "data": [{"id": "gpt-x", "object": "model"}, {"id": "claude-x"}]},
    ],
)
@respx.mock
def test_refresh_reads_other_gateway_shapes(client: TestClient, reply: object) -> None:
    """A `models` list, a bare list and OpenAI's list shape all give the model ids."""
    respx.get("https://api.anthropic.com/v1/models").mock(return_value=httpx.Response(200, json=reply))
    body = client.post("/api/models/refresh").json()
    assert [m["id"] for m in body["models"]] == ["gpt-x", "claude-x"]


@respx.mock
def test_an_empty_list_shows_what_the_gateway_answered(client: TestClient) -> None:
    """No models found: the 502 shows the start of the reply, to see its shape."""
    respx.get("https://api.anthropic.com/v1/models").mock(
        return_value=httpx.Response(200, json={"result": {"items": []}})
    )
    r = client.post("/api/models/refresh")
    assert r.status_code == 502
    assert (
        '{"result": {"items": []}}' in r.json()["error"]["message"]
        or '"items"' in r.json()["error"]["message"]
    )


@respx.mock
def test_refresh_reads_a_gateway_catalog_and_keeps_the_claude_tools_models(client: TestClient) -> None:
    """A gateway `catalog` of tools: only the Claude/Anthropic tools' models are kept (Gemini's would not work
    through claude)."""
    reply = {
        "service": "LLM Gateway",
        "catalog": [
            {"tool": "CURL / Gemini", "base_path": "/v1beta", "models": ["gemini-4-argon"]},
            {
                "tool": "Claude Code / Anthropic",
                "base_path": "/v1",
                "models": ["claude-sonnet-4-5", "claude-opus-4"],
            },
            {"tool": "OpenAI", "base_path": "/openai/v1", "models": ["gpt-x"]},
        ],
    }
    respx.get("https://api.anthropic.com/v1/models").mock(return_value=httpx.Response(200, json=reply))
    body = client.post("/api/models/refresh").json()
    assert [m["id"] for m in body["models"]] == ["claude-sonnet-4-5", "claude-opus-4"]


@respx.mock
def test_a_catalog_without_a_claude_tool_keeps_every_model(client: TestClient) -> None:
    """No tool looks like Claude: every catalog model is offered."""
    reply = {"catalog": [{"tool": "Gemini", "models": ["g-1"]}, {"tool": "Other", "models": [{"id": "o-1"}]}]}
    respx.get("https://api.anthropic.com/v1/models").mock(return_value=httpx.Response(200, json=reply))
    assert [m["id"] for m in client.post("/api/models/refresh").json()["models"]] == ["g-1", "o-1"]
