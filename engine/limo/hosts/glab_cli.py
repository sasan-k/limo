"""GitLab through the glab CLI: every API call is `glab api`, so glab's own login and host settings apply
and Limo keeps no GitLab token."""

import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

from limo.executor.ports import Executor, ExecutorError
from limo.hosts.gitlab import GitLabHost
from limo.hosts.ports import HostError, host_reason

API_PREFIX = "/api/v4/"
STATUS_LINE = re.compile(r"^HTTP/\S+\s+(\d{3})")
HEAD_END = re.compile(r"\r?\n\r?\n")
GLAB_ENV = ("XDG_CONFIG_HOME", "GLAB_CONFIG_DIR", "DBUS_SESSION_BUS_ADDRESS", "SSL_CERT_FILE", "SSL_CERT_DIR")
QUIET = {"NO_PROMPT": "1", "GLAB_NO_PROMPT": "1", "GLAB_CHECK_UPDATE": "false", "NO_COLOR": "1"}


class GlabGitLabHost(GitLabHost):
    """The GitLab adapter with `glab api --hostname <server of the repo's git URL>` as its transport."""

    login_hint = "; run glab auth login --hostname {server}"

    def __init__(self, executor: Executor, cwd: Path, timeout_s: float, glab: str = "glab") -> None:
        super().__init__(None, None, timeout_s)
        self._executor = executor
        self._cwd = cwd
        self._timeout_s = timeout_s
        self._glab = glab

    def _request(self, method: str, path: str, json_body: Any = None) -> Any:
        endpoint, body = self._call(method, path, json_body)
        try:
            return json.loads(body) if body.strip() else None
        except json.JSONDecodeError as e:
            raise HostError(f"gitlab {method} {endpoint} failed: unreadable answer: {e}") from None

    def _text(self, path: str) -> str:
        return self._call("GET", path, None)[1]

    def _call(self, method: str, path: str, json_body: Any) -> tuple[str, str]:
        """Run `glab api`: the endpoint (for errors) and the answer's body."""
        url = httpx.URL(path)
        endpoint = url.raw_path.decode().removeprefix(API_PREFIX)
        argv = [self._glab, "api", "--hostname", url.host, "--method", method, "--include", endpoint]
        env = {name: os.environ[name] for name in GLAB_ENV if name in os.environ} | QUIET
        try:
            result = self._executor.run([*argv, *fields(json_body)], self._cwd, self._timeout_s, env)
        except ExecutorError:
            raise HostError(f"gitlab {method} {endpoint} failed: glab did not run") from None
        status, body = split_response(result.stdout)
        if status is None:
            reason = (result.stderr.strip().splitlines() or ["no output"])[-1][:200]
            raise HostError(f"gitlab {method} {endpoint} failed: glab: {reason}")
        if status >= 400:
            raise HostError(f"gitlab {method} {endpoint} failed: {status}{host_reason(body)}")
        return endpoint, body


def fields(body: Any) -> list[str]:
    """A flat JSON body as glab fields: `-F` for booleans and numbers (typed), `-f` for strings."""
    args: list[str] = []
    for key, value in (body or {}).items():
        if isinstance(value, bool):
            args += ["-F", f"{key}={'true' if value else 'false'}"]
        elif isinstance(value, int | float):
            args += ["-F", f"{key}={value}"]
        else:
            args += ["-f", f"{key}={value}"]
    return args


def split_response(stdout: str) -> tuple[int | None, str]:
    """`glab api --include` output: the HTTP status line and headers, a blank line, the body."""
    status = STATUS_LINE.match(stdout)
    if status is None:
        return None, ""
    parts = HEAD_END.split(stdout, maxsplit=1)
    return int(status.group(1)), parts[1] if len(parts) > 1 else ""
