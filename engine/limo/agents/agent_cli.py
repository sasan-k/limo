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
LOGIN_ENV = ("CLAUDE_CODE_OAUTH_TOKEN",)  # the Claude login when it is set in the environment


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
    """The agent CLI and its auth: saved from the Settings page, else `LIMO_CLAUDE_AUTH` (ADR-23)."""

    def __init__(self, repo: AgentCliRepo, default_auth: ClaudeAuth, api_key: SecretStr | None) -> None:
        self._repo = repo
        self._default = AgentCliChoice(auth=default_auth)
        self._api_key = api_key

    def current(self) -> AgentCliChoice:
        return self._repo.get() or self._default

    def view(self) -> AgentCliView:
        return AgentCliView(**self.current().model_dump(), api_key_set=self._api_key is not None)

    def set(self, choice: AgentCliChoice) -> AgentCliView:
        if choice.auth == "api_key" and self._api_key is None:
            raise Unprocessable("api_key_not_set", "ANTHROPIC_API_KEY is not set in the engine's environment")
        self._repo.set(choice)
        return self.view()

    def auth_env(self) -> dict[str, str]:
        """The environment the CLI authenticates with, on top of PATH and HOME; read at each run's start."""
        env = _passed(CONFIG_ENV)
        if self.current().auth == "login":
            return env | _passed(LOGIN_ENV)
        if self._api_key is None:
            raise LlmError("agent CLI auth is API key, but ANTHROPIC_API_KEY is not set")
        return env | {"ANTHROPIC_API_KEY": self._api_key.get_secret_value()}


def _passed(names: tuple[str, ...]) -> dict[str, str]:
    return {name: os.environ[name] for name in names if name in os.environ}
