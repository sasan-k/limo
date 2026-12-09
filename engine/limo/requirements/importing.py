"""Import issue: an issue on the project's host becomes a requirement document (RQ-n) that names it as its
source. Spec then runs on it like on any requirement; a ticket of it may take the issue over (adopt it)."""

import hashlib
import re
from pathlib import Path

from pydantic import BaseModel, Field

from limo.common.errors import Unprocessable
from limo.hosts.ports import HostError, HostIssue
from limo.hosts.repo_url import parse_repo, repo_host
from limo.requirements.paths import rq_dir

NUMBER = re.compile(r"^#?(\d{1,9})$")
ISSUE_URL = re.compile(
    r"^https?://(?P<host>[^/\s]+)/(?P<repo>.+?)(?:/-)?/(?:issues|work_items)/(?P<number>\d{1,9})/?(?:[?#].*)?$"
)
SOURCE = re.compile(r"^source: (\S+)$", re.M)
SOURCE_ISSUE = re.compile(r"^source_issue: (\d+)$", re.M)
SOURCE_BRANCH = re.compile(r"^source_branch: (\S+)$", re.M)
SOURCE_HASH = re.compile(r"^source_hash: ([0-9a-f]+)$", re.M)
SOURCE_PR = re.compile(r"^source_pr: (\d+) (\S+)$", re.M)
STARTED_FILE = "started.md"  # what the existing branch already holds, for spec and plan
DIGEST_LIMIT = 30_000  # characters of the existing branch's diff kept in started.md
FRONT = re.compile(r"\A---\n(.*?)\n---\n", re.S)


class IssueSource(BaseModel):
    """The host issue a requirement was imported from."""

    number: int
    url: str
    branch: str = ""  # a branch already started on the issue, which one ticket continues
    pr: int = 0  # that branch's open MR/PR
    pr_url: str = ""
    hash: str = Field(
        default="", exclude=True
    )  # the issue's text (title, body, comments) when it was imported or last brought in


def issue_number(text: str, git_url: str) -> int:
    """The issue number in `text`: `123`, `#123` or the issue's URL (GitLab: `/-/issues/n` or
    `/-/work_items/n`), which must be on the project's repo."""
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


def started_text(source: IssueSource, digest: str) -> str:
    """started.md: the work already on the issue's branch, which the ticket that continues it builds on."""
    pr = f" (open MR/PR #{source.pr}: {source.pr_url})" if source.pr else ""
    return (
        f"# Work already started on issue #{source.number}\n\n"
        f"Branch `{source.branch}`{pr} already holds the commits below. The ticket that continues it"
        " builds on this branch: its plan covers only what is still missing.\n\n"
        f"{digest}"
    )


def started_note(source: IssueSource) -> str:
    """The line request.md gets when the issue already has a branch."""
    pr = f" with open MR/PR #{source.pr}" if source.pr else ""
    return (
        f"Work already started: branch `{source.branch}`{pr}; its commits and diff are in {STARTED_FILE}."
        " Mark the ticket whose scenarios that code covers with `continues: <branch>`."
    )


def issue_hash(issue: HostIssue) -> str:
    """What an edit changes: the issue's title, text and human comments (none the agent wrote)."""
    return hashlib.sha256(request_body(issue).encode()).hexdigest()[:16]


def source_lines(source: IssueSource | None) -> str:
    """The request.md front matter lines that name the source issue ("" when there is none)."""
    if source is None:
        return ""
    lines = f"source: {source.url}\nsource_issue: {source.number}\n"
    if source.branch:
        lines += f"source_branch: {source.branch}\n"
    if source.pr:
        lines += f"source_pr: {source.pr} {source.pr_url}\n"
    if source.hash:
        lines += f"source_hash: {source.hash}\n"
    return lines


def read_source(request: str) -> IssueSource | None:
    """The source issue named in a request.md's front matter, or None."""
    front = FRONT.match(request)
    if front is None:
        return None
    url, number = SOURCE.search(front.group(1)), SOURCE_ISSUE.search(front.group(1))
    if url is None or number is None:
        return None
    branch, pr = SOURCE_BRANCH.search(front.group(1)), SOURCE_PR.search(front.group(1))
    digest = SOURCE_HASH.search(front.group(1))
    return IssueSource(
        number=int(number.group(1)),
        url=url.group(1),
        branch=branch.group(1) if branch else "",
        pr=int(pr.group(1)) if pr else 0,
        pr_url=pr.group(2) if pr else "",
        hash=digest.group(1) if digest else "",
    )


def requirement_source(workspace: Path, requirement: str) -> IssueSource | None:
    """The issue requirement `requirement` was imported from, or None."""
    request = rq_dir(workspace, requirement) / "request.md"
    return read_source(request.read_text()) if request.is_file() else None
