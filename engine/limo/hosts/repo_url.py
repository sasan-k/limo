import re

from limo.hosts.ports import HostError

_SEGMENT = r"[A-Za-z0-9_.\-]+"
_PATH = rf"{_SEGMENT}(?:/{_SEGMENT})+"
_PATTERNS = (
    re.compile(rf"^https://(?P<host>[^/\s]+)/(?P<path>{_PATH})/?$"),
    re.compile(rf"^ssh://git@(?P<host>[^/:\s]+)(?::\d+)?/(?P<path>{_PATH})/?$"),
    re.compile(rf"^git@(?P<host>[^:/\s]+):(?P<path>{_PATH})/?$"),
)


def _match(git_url: str) -> re.Match[str]:
    for pattern in _PATTERNS:
        match = pattern.match(git_url)
        if match:
            return match
    raise HostError("unsupported git url")


def parse_repo(git_url: str) -> str:
    return re.sub(r"\.git$", "", _match(git_url).group("path"))


def repo_host(git_url: str) -> str:
    """The server name of a git URL: `gitlab.example.com` for git@gitlab.example.com:team/app.git."""
    return _match(git_url).group("host").rsplit("@", 1)[-1].split(":")[0]
