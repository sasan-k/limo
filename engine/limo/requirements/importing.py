"""Import issue: an issue on the project's host becomes a requirement document (RQ-n) that names it as its
source. Spec then runs on it like on any requirement; a ticket of it may take the issue over (adopt it)."""

import re
from pathlib import Path

from pydantic import BaseModel

from limo.common.errors import Unprocessable
from limo.hosts.ports import HostError, HostIssue
from limo.hosts.repo_url import parse_repo, repo_host
from limo.requirements.paths import rq_dir

NUMBER = re.compile(r"^#?(\d{1,9})$")
ISSUE_URL = re.compile(
    r"^https?://(?P<host>[^/\s]+)/(?P<repo>.+?)(?:/-)?/issues/(?P<number>\d{1,9})/?(?:[?#].*)?$"
)
SOURCE = re.compile(r"^source: (\S+)$", re.M)
SOURCE_ISSUE = re.compile(r"^source_issue: (\d+)$", re.M)
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


class IssueSource(BaseModel):
    """The host issue a requirement was imported from."""

    number: int
    url: str


def issue_number(text: str, git_url: str) -> int:
    """The issue number in `text`: `123`, `#123` or the issue's URL, which must be on the project's repo."""
    value = text.strip()
    match = NUMBER.match(value)
    if match:
        return int(match.group(1))
    match = ISSUE_URL.match(value)
    if match is None:
        raise Unprocessable("validation_error", "give an issue number (#123) or its URL")
    try:
        same = match.group("host") == repo_host(git_url) and match.group("repo") == parse_repo(git_url)
    except HostError:
        same = False
    if not same:
        raise Unprocessable("issue_other_repo", f"the issue is not on this project's repo ({git_url})")
    return int(match.group("number"))


def request_body(issue: HostIssue) -> str:
    """The issue as a requirement document: its title, where it came from, its text and its comments."""
    parts = [f"# {issue.title.strip()}", f"Imported from {issue.url}"]
    if issue.labels:
        parts[-1] += f" (labels: {', '.join(issue.labels)})"
    parts.append(issue.body.strip() or "(the issue has no description)")
    if issue.comments:
        parts.append("## Comments on the issue")
        parts += [f"**@{c.author or 'someone'}:**\n\n{c.body.strip()}" for c in issue.comments]
    return "\n\n".join(parts)


def source_lines(source: IssueSource | None) -> str:
    """The request.md front matter lines that name the source issue ("" when there is none)."""
    return f"source: {source.url}\nsource_issue: {source.number}\n" if source else ""


def read_source(request: str) -> IssueSource | None:
    """The source issue named in a request.md's front matter, or None."""
    front = FRONT.match(request)
    if front is None:
        return None
    url, number = SOURCE.search(front.group(1)), SOURCE_ISSUE.search(front.group(1))
    if url is None or number is None:
        return None
    return IssueSource(number=int(number.group(1)), url=url.group(1))


def requirement_source(workspace: Path, requirement: str) -> IssueSource | None:
    """The issue requirement `requirement` was imported from, or None."""
    request = rq_dir(workspace, requirement) / "request.md"
    return read_source(request.read_text()) if request.is_file() else None
