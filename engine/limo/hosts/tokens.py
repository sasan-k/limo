"""Where a host adapter gets its API token: a fixed token from `.env`, or the glab CLI's login."""

import os
import re
from pathlib import Path
from typing import Protocol

from pydantic import SecretStr

from limo.executor.ports import CommandResult, Executor, ExecutorError

GLAB_ENV = ("XDG_CONFIG_HOME", "GLAB_CONFIG_DIR", "DBUS_SESSION_BUS_ADDRESS")  # config dir and keyring
STATUS_TOKEN = re.compile(r"Token:\s*(\S+)")


class TokenSource(Protocol):
    def get(self, server: str) -> str | None:
        """The token to send to `server`, or None when there is none."""
        ...

    def renew(self, server: str) -> bool:
        """After a 401: fetch a fresh token; True when there is a new one to retry with."""
        ...


class StaticToken:
    def __init__(self, token: SecretStr | None) -> None:
        self._token = token

    def get(self, server: str) -> str | None:
        return None if self._token is None else self._token.get_secret_value()

    def renew(self, server: str) -> bool:
        return False


class GlabToken:
    """The token of `glab auth login` for each GitLab server. Read from glab when first needed and kept only
    in memory; after a 401, `glab auth status` (which refreshes an expired browser login) and read again."""

    def __init__(self, executor: Executor, cwd: Path, timeout_s: float, glab: str = "glab") -> None:
        self._executor = executor
        self._cwd = cwd
        self._timeout_s = timeout_s
        self._glab = glab
        self._tokens: dict[str, str | None] = {}

    def get(self, server: str) -> str | None:
        if self._tokens.get(server) is None:
            self._tokens[server] = self._read(server)
        return self._tokens[server]

    def renew(self, server: str) -> bool:
        old = self._tokens.get(server)
        self._tokens[server] = self._read(server, refresh=True)
        return self._tokens[server] is not None and self._tokens[server] != old

    def _read(self, server: str, refresh: bool = False) -> str | None:
        """`glab config get token`; a token kept in the keyring (or a refresh) needs `glab auth status`."""
        if not refresh:
            stored = self._run("config", "get", "token", "--host", server)
            if stored is not None and stored.code == 0 and stored.stdout.strip():
                return stored.stdout.strip()
        status = self._run("auth", "status", "--hostname", server, "--show-token")
        found = None if status is None else STATUS_TOKEN.search(status.stdout + status.stderr)
        return None if found is None else found.group(1)

    def _run(self, *args: str) -> CommandResult | None:
        env = {name: os.environ[name] for name in GLAB_ENV if name in os.environ}
        try:
            return self._executor.run([self._glab, *args], self._cwd, self._timeout_s, env)
        except ExecutorError:
            return None
