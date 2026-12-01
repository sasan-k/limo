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
    login_hint = ""  # how to sign in, with {server}

    def __init__(
        self,
        token: "SecretStr | TokenSource | None",
        api_url: str | None,
        timeout_s: float,
        client: httpx.Client | None = None,
    ) -> None:
        self._tokens: TokenSource = (
            StaticToken(token) if token is None or isinstance(token, SecretStr) else token
        )
        self._client = client or httpx.Client(base_url=api_url or "", timeout=timeout_s)
        self._logins: dict[str, str] = {}

    def _auth_headers(self, token: str) -> dict[str, str]:
        raise NotImplementedError

    def _request(self, method: str, path: str, json_body: Any = None) -> Any:
        server = httpx.URL(path).host or self._client.base_url.host  # a path may be a full URL (GitLab)
        token = self._tokens.get(server)
        if token is None:
            raise HostError(
                f"{self.label} token not configured for {server}{self.login_hint.format(server=server)}"
            )
        response = self._send(method, path, json_body, token)
        if response.status_code == 401 and self._tokens.renew(server):  # an expired login renewed: retry once
            response = self._send(method, path, json_body, self._tokens.get(server) or "")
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

    def _me(self, api: str = "") -> str:
        """The token owner's login on the API at `api` (the configured one when empty)."""
        if api not in self._logins:
            self._logins[api] = str(self._request("GET", f"{api}/user")[self.user_field])
        return self._logins[api]

    def _repo(self, project: HostProject) -> str:
        return parse_repo(project.git_url)
