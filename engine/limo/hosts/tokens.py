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
    def get(self) -> str | None:
        """The token to send, or None when there is none."""
        ...

    def renew(self) -> bool:
        """After a 401: fetch a fresh token; True when there is a new one to retry with."""
        ...


class StaticToken:
    def __init__(self, token: SecretStr | None) -> None:
        self._token = token

    def get(self) -> str | None:
        return None if self._token is None else self._token.get_secret_value()

    def renew(self) -> bool:
        return False


class GlabToken:
    """The token of `glab auth login` for one GitLab host. Read from glab when first needed and kept only in
    memory; after a 401, `glab auth status` (which refreshes an expired browser login) and read again."""

    def __init__(
        self, executor: Executor, hostname: str, cwd: Path, timeout_s: float, glab: str = "glab"
    ) -> None:
        self._executor = executor
        self._hostname = hostname
        self._cwd = cwd
        self._timeout_s = timeout_s
        self._glab = glab
        self._token: str | None = None

    def get(self) -> str | None:
        if self._token is None:
            self._token = self._read()
        return self._token

    def renew(self) -> bool:
        old = self._token
        self._token = self._read(refresh=True)
        return self._token is not None and self._token != old

    def _read(self, refresh: bool = False) -> str | None:
        """`glab config get token`; a token kept in the keyring (or a refresh) needs `glab auth status`."""
        if not refresh:
            stored = self._run("config", "get", "token", "--host", self._hostname)
            if stored is not None and stored.code == 0 and stored.stdout.strip():
                return stored.stdout.strip()
        status = self._run("auth", "status", "--hostname", self._hostname, "--show-token")
        found = None if status is None else STATUS_TOKEN.search(status.stdout + status.stderr)
        return None if found is None else found.group(1)

    def _run(self, *args: str) -> CommandResult | None:
        env = {name: os.environ[name] for name in GLAB_ENV if name in os.environ}
        try:
            return self._executor.run([self._glab, *args], self._cwd, self._timeout_s, env)
        except ExecutorError:
            return None
