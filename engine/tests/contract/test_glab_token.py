from collections.abc import Mapping, Sequence
from pathlib import Path

import httpx
import pytest

from limo.executor.ports import CommandResult, ExecutorError
from limo.hosts.gitlab import GitLabHost
from limo.hosts.ports import HostError, HostProject
from limo.hosts.tokens import GlabToken

GL = "https://gitlab.test/api/v4"
PROJECT = HostProject("shop", "https://gitlab.test/acme/shop.git", "gitlab")
STATUS = "gitlab.test\n  ✓ Logged in to gitlab.test as dev\n  ✓ Token: {token}\n"


class FakeGlab:
    """glab with a stored token (`config get token`) and the token `auth status` shows (after a refresh)."""

    def __init__(self, stored: str = "", shown: str = "", missing: bool = False) -> None:
        self.stored, self.shown, self.missing = stored, shown, missing
        self.calls: list[list[str]] = []

    def run(
        self, argv: Sequence[str], cwd: Path, timeout_s: float, env: Mapping[str, str] | None = None
    ) -> CommandResult:
        self.calls.append(list(argv))
        if self.missing:
            raise ExecutorError("glab: not found")
        if argv[1:3] == ["config", "get"]:
            return CommandResult(0, f"{self.stored}\n", "")
        if not self.shown:
            return CommandResult(1, "", "gitlab.test\n  x not logged in\n")
        return CommandResult(0, "", STATUS.format(token=self.shown))


def gitlab(glab: FakeGlab) -> GitLabHost:
    return GitLabHost(GlabToken(glab, Path("/"), 5.0), GL, 5.0)


@pytest.mark.respx(assert_all_called=False)
def test_ft_31_1_glab_login_token_is_sent_as_bearer(respx_mock) -> None:
    """FT-31.1 without GITLAB_TOKEN the glab login's token is read once, for the configured host, and sent
    as a Bearer token."""
    route = respx_mock.get(f"{GL}/projects/acme%2Fshop").mock(return_value=httpx.Response(200, json={}))
    glab = FakeGlab(stored="oauth-1")
    host = gitlab(glab)
    host.repo_access(PROJECT)
    host.repo_access(PROJECT)
    assert route.calls.last.request.headers["Authorization"] == "Bearer oauth-1"
    assert glab.calls == [["glab", "config", "get", "token", "--host", "gitlab.test"]]


@pytest.mark.respx(assert_all_called=False)
def test_ft_31_2_keyring_token_comes_from_auth_status(respx_mock) -> None:
    """FT-31.2 a token glab keeps in the keyring (none in its config) is read from `glab auth status`."""
    route = respx_mock.get(f"{GL}/projects/acme%2Fshop").mock(return_value=httpx.Response(200, json={}))
    gitlab(FakeGlab(shown="oauth-2")).repo_access(PROJECT)
    assert route.calls.last.request.headers["Authorization"] == "Bearer oauth-2"


@pytest.mark.respx(assert_all_called=False)
def test_ft_31_3_expired_login_is_renewed_once(respx_mock) -> None:
    """FT-31.3 a 401 asks glab again (which refreshes the login) and retries once with the new token."""
    route = respx_mock.get(f"{GL}/projects/acme%2Fshop").mock(
        side_effect=lambda r: httpx.Response(
            200 if r.headers["Authorization"] == "Bearer new" else 401, json={}
        )
    )
    glab = FakeGlab(stored="old", shown="new")
    gitlab(glab).repo_access(PROJECT)
    assert route.call_count == 2
    with pytest.raises(HostError, match="401"):  # the renewed token is refused too: no endless retry
        gitlab(FakeGlab(stored="old", shown="old")).repo_access(PROJECT)


@pytest.mark.respx(assert_all_called=False)
def test_ft_31_4_no_glab_login_is_not_configured(respx_mock) -> None:
    """FT-31.4 glab missing or not logged in: the token is not configured and no HTTP call is made."""
    route = respx_mock.route().mock(return_value=httpx.Response(200, json={}))
    for glab in (FakeGlab(), FakeGlab(missing=True)):
        with pytest.raises(HostError, match="token not configured"):
            gitlab(glab).repo_access(PROJECT)
    assert not route.called


@pytest.mark.respx(assert_all_called=False)
def test_ft_31_5_self_hosted_gitlab_from_the_git_url(respx_mock) -> None:
    """FT-31.5 without LIMO_GITLAB_API_URL the API and the glab login are those of the server in the repo's
    git URL (a self-hosted GitLab, ssh URL)."""
    route = respx_mock.get("https://git.corp.test/api/v4/projects/team%2Fsub%2Fauthz").mock(
        return_value=httpx.Response(200, json={})
    )
    glab = FakeGlab(stored="corp-1")
    host = GitLabHost(GlabToken(glab, Path("/"), 5.0), None, 5.0)
    host.repo_access(HostProject("authz", "git@git.corp.test:team/sub/authz.git", "gitlab"))
    assert route.calls.last.request.headers["Authorization"] == "Bearer corp-1"
    assert glab.calls == [["glab", "config", "get", "token", "--host", "git.corp.test"]]
