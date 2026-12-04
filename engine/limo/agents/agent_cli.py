import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, SecretStr

from limo.common.errors import Unprocessable
from limo.llm.ports import LlmError
from limo.store.db import connect

AgentCliName = Literal["claude"]
ClaudeAuth = Literal["login", "api_key"]  # the user's Claude login, or ANTHROPIC_API_KEY (ADR-23)
# Where the CLI keeps its config, and how it reaches the API (proxy, corporate CA certificates).
CONFIG_ENV = (
    "CLAUDE_CONFIG_DIR",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "NO_PROXY",
    "no_proxy",
    "NODE_EXTRA_CA_CERTS",
    "NODE_USE_SYSTEM_CA",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
)
# Which API the CLI calls: a company LLM gateway sets these in ~/.claude/settings.json `env`.
GATEWAY_ENV = ("ANTHROPIC_BASE_URL", "ANTHROPIC_CUSTOM_HEADERS", "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS")
LOGIN_ENV = ("CLAUDE_CODE_OAUTH_TOKEN",)  # the Claude login when it is set in the environment
API_KEY_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


DEFAULT_BASE_URL = "https://api.anthropic.com"


class ApiTarget(BaseModel):
    base_url: str
    headers: dict[str, str]


class AgentCliChoice(BaseModel):
    cli: AgentCliName = "claude"
    auth: ClaudeAuth


class AgentCliView(AgentCliChoice):
    api_key_set: bool


class AgentCliRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self) -> AgentCliChoice | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute("SELECT cli, auth FROM agent_cli WHERE id = 1").fetchone()
        finally:
            conn.close()
        return None if row is None else AgentCliChoice(cli=row["cli"], auth=row["auth"])

    def set(self, choice: AgentCliChoice) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO agent_cli (id, cli, auth, updated_at) VALUES (1, ?, ?, ?)"
                " ON CONFLICT(id) DO UPDATE SET cli = excluded.cli, auth = excluded.auth,"
                " updated_at = excluded.updated_at",
                (choice.cli, choice.auth, datetime.now(UTC).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()


class AgentCliSettings:
    """The agent CLI and its auth: saved from the Settings page, else `LIMO_CLAUDE_AUTH` (ADR-23).

    The CLI runs with `--setting-sources ""`, so its env comes from here: the engine's env, overlaid by
    the `env` block of the user's Claude settings file, then filtered to the names below.
    """

    def __init__(
        self,
        repo: AgentCliRepo,
        default_auth: ClaudeAuth,
        api_key: SecretStr | None,
        claude_settings: Path | None = None,
    ) -> None:
        self._repo = repo
        self._default = AgentCliChoice(auth=default_auth)
        self._api_key = api_key
        self._claude_settings = claude_settings

    def current(self) -> AgentCliChoice:
        return self._repo.get() or self._default

    def view(self) -> AgentCliView:
        return AgentCliView(**self.current().model_dump(), api_key_set=bool(self._key_env()))

    def set(self, choice: AgentCliChoice) -> AgentCliView:
        if choice.auth == "api_key" and not self._key_env():
            raise Unprocessable(
                "api_key_not_set", "ANTHROPIC_API_KEY is not set for the engine or in Claude's settings"
            )
        self._repo.set(choice)
        return self.view()

    def auth_env(self) -> dict[str, str]:
        """The environment the CLI connects and signs in with, on top of PATH and HOME; read at each run's
        start."""
        source = self._source()
        env = _pick(source, CONFIG_ENV + GATEWAY_ENV)
        if self.current().auth == "login":
            return env | _pick(source, LOGIN_ENV)
        key = self._key_env()
        if not key:
            raise LlmError("agent CLI auth is API key, but ANTHROPIC_API_KEY is not set")
        return env | key

    def api_target(self) -> ApiTarget:
        """Where and how the CLI's API is called directly (to list models): its gateway, custom headers and
        credentials, as the CLI would send them."""
        source = self._source()
        base = source.get("ANTHROPIC_BASE_URL") or DEFAULT_BASE_URL
        headers = {"anthropic-version": "2023-06-01"} | _custom_headers(
            source.get("ANTHROPIC_CUSTOM_HEADERS", "")
        )
        key = self._key_env()
        if "ANTHROPIC_API_KEY" in key:
            headers["x-api-key"] = key["ANTHROPIC_API_KEY"]
        token = key.get("ANTHROPIC_AUTH_TOKEN") or source.get("CLAUDE_CODE_OAUTH_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if "x-api-key" not in headers and "Authorization" not in headers:
            raise Unprocessable("api_key_not_set", "no ANTHROPIC_API_KEY or token to list the models with")
        return ApiTarget(base_url=base.rstrip("/"), headers=headers)

    def _key_env(self) -> dict[str, str]:
        key = _pick(self._source(), API_KEY_ENV)
        if self._api_key is not None and "ANTHROPIC_API_KEY" not in key:
            key["ANTHROPIC_API_KEY"] = self._api_key.get_secret_value()
        return key

    def _source(self) -> dict[str, str]:
        return dict(os.environ) | self._settings_env()

    def _settings_env(self) -> dict[str, str]:
        path = self._claude_settings or _claude_dir() / "settings.json"
        try:
            env = json.loads(path.read_text()).get("env") or {}
        except (OSError, ValueError, AttributeError):
            return {}
        return {str(k): str(v) for k, v in env.items()} if isinstance(env, dict) else {}


def _claude_dir() -> Path:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(configured) if configured else Path.home() / ".claude"


def _pick(source: dict[str, str], names: tuple[str, ...]) -> dict[str, str]:
    return {name: source[name] for name in names if name in source}


def _custom_headers(raw: str) -> dict[str, str]:
    """ANTHROPIC_CUSTOM_HEADERS: one `Name: value` per line."""
    pairs = (line.split(":", 1) for line in raw.splitlines() if ":" in line)
    return {name.strip(): value.strip() for name, value in pairs if name.strip()}
