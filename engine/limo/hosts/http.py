from typing import Any

import httpx
from pydantic import SecretStr

from limo.hosts.ports import HostError, HostProject
from limo.hosts.repo_url import parse_repo
from limo.hosts.tokens import StaticToken, TokenSource


class HttpHost:
    """REST plumbing shared by the GitHub and GitLab adapters. Tokens never appear in errors (ADR-9)."""

    label = ""
    user_field = ""

    def __init__(
        self,
        token: "SecretStr | TokenSource | None",
        api_url: str,
        timeout_s: float,
        client: httpx.Client | None = None,
    ) -> None:
        self._tokens: TokenSource = (
            StaticToken(token) if token is None or isinstance(token, SecretStr) else token
        )
        self._client = client or httpx.Client(base_url=api_url, timeout=timeout_s)
        self._login: str | None = None

    def _auth_headers(self, token: str) -> dict[str, str]:
        raise NotImplementedError

    def _request(self, method: str, path: str, json_body: Any = None) -> Any:
        token = self._tokens.get()
        if token is None:
            raise HostError(f"{self.label} token not configured")
        response = self._send(method, path, json_body, token)
        if response.status_code == 401 and self._tokens.renew():  # an expired login renewed: retry once
            response = self._send(method, path, json_body, self._tokens.get() or "")
        if response.status_code >= 400:
            raise HostError(f"{self.label} {method} {path} failed: {response.status_code}")
        if response.status_code == 204:
            return None
        return response.json()

    def _send(self, method: str, path: str, json_body: Any, token: str) -> httpx.Response:
        try:
            return self._client.request(method, path, json=json_body, headers=self._auth_headers(token))
        except httpx.HTTPError:
            raise HostError(f"{self.label} {method} {path} failed: transport error") from None

    def _me(self) -> str:
        if self._login is None:
            self._login = str(self._request("GET", "/user")[self.user_field])
        return self._login

    def _repo(self, project: HostProject) -> str:
        return parse_repo(project.git_url)
