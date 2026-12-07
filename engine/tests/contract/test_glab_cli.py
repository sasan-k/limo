import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from limo.executor.local import OUTPUT_LIMIT, LocalExecutor
from limo.executor.ports import CommandResult, ExecutorError
from limo.hosts.glab_cli import GlabGitLabHost
from limo.hosts.ports import LIMO_MARK, HostError, HostProject, MergeRequestRef

PROJECT = HostProject("authz", "git@git.corp.test:team/sub/authz.git", "gitlab")
ID = "projects/team%2Fsub%2Fauthz"


class FakeGlab:
    """`glab api --include`: answers per (method, endpoint) with a status and JSON body."""

    def __init__(self, answers: dict[tuple[str, str], tuple[int, Any]], fail: str = "") -> None:
        self.answers, self.fail = answers, fail
        self.calls: list[list[str]] = []

    def run(
        self, argv: Sequence[str], cwd: Path, timeout_s: float, env: Mapping[str, str] | None = None
    ) -> CommandResult:
        self.calls.append(list(argv))
        if self.fail == "missing":
            raise ExecutorError("glab: not found")
        if self.fail:
            return CommandResult(1, "", f"{self.fail}\n")
        method, endpoint = argv[argv.index("--method") + 1], argv[argv.index("--include") + 1]
        status, body = self.answers[(method, endpoint)]
        head = f"HTTP/2.0 {status} X\r\nContent-Type: application/json\r\n\r\n"
        return CommandResult(0 if status < 400 else 1, head + json.dumps(body), "")


def host(glab: FakeGlab) -> GlabGitLabHost:
    return GlabGitLabHost(glab, Path("/"), 5.0)


def test_ft_31_1_every_call_goes_through_glab_api_on_the_repo_server() -> None:
    """FT-31.1 GitLab calls run `glab api` against the server of the repo's git URL (self-hosted, ssh URL):
    glab's own login applies and no token is sent by Limo."""
    perms = {"permissions": {"project_access": {"access_level": 30}, "group_access": None}}
    glab = FakeGlab({("GET", ID): (200, perms)})
    assert host(glab).repo_access(PROJECT).can_push is True
    assert glab.calls == [["glab", "api", "--hostname", "git.corp.test", "--method", "GET", "--include", ID]]


def test_ft_31_2_bodies_become_glab_fields() -> None:
    """FT-31.2 strings are sent as -f fields, booleans as typed -F fields."""
    mr = {"iid": 7, "web_url": "https://git.corp.test/team/sub/authz/-/merge_requests/7"}
    glab = FakeGlab(
        {("POST", f"{ID}/merge_requests"): (201, mr), ("PUT", f"{ID}/merge_requests/7/merge"): (200, {})}
    )
    ref = host(glab).open_merge_request(PROJECT, "limo/TKT-1", "main", "TKT-1 (cart)")
    host(glab).enable_auto_merge(PROJECT, 7)
    assert ref == MergeRequestRef(7, mr["web_url"])
    assert glab.calls[0][-6:] == [
        "-f",
        "source_branch=limo/TKT-1",
        "-f",
        "target_branch=main",
        "-f",
        "title=TKT-1 (cart)",
    ]
    assert glab.calls[1][-4:] == ["-F", "merge_when_pipeline_succeeds=true", "-F", "auto_merge=true"]


def test_ft_31_3_status_reads_the_users_own_notes_but_not_limos() -> None:
    """FT-31.3 MR status: the MR, approvals and notes. Notes of the signed-in user count (Limo may act with
    their glab login); only Limo's own marked notes and system notes are skipped."""
    base = f"{ID}/merge_requests/7"
    notes = [
        {"id": 1, "body": "mine", "system": False, "author": {"username": "dev"}},
        {"id": 2, "body": "rename", "system": False, "author": {"username": "rev"}},
        {"id": 3, "body": f"{LIMO_MARK}\nPlease review", "system": False, "author": {"username": "dev"}},
        {"id": 4, "body": "added 1 commit", "system": True, "author": {"username": "dev"}},
    ]
    glab = FakeGlab(
        {
            ("GET", base): (200, {"state": "opened"}),
            ("GET", f"{base}/approvals"): (200, {"approved": False}),
            ("GET", f"{base}/notes?sort=asc&per_page=100&page=1"): (200, notes),
        }
    )
    status = host(glab).merge_request_status(PROJECT, 7)
    assert (status.state, [c.body for c in status.change_requests]) == ("open", ["mine", "rename"])


@pytest.mark.parametrize(
    ("glab", "error"),
    [
        (
            FakeGlab({("GET", ID): (404, {"message": "404 Project Not Found"})}),
            "failed: 404: 404 Project Not Found",
        ),
        (FakeGlab({}, fail="glab: not logged in to git.corp.test"), "glab: not logged in to git.corp.test"),
        (FakeGlab({}, fail="missing"), "glab did not run"),
    ],
)
def test_ft_31_4_glab_failures_are_host_errors(glab: FakeGlab, error: str) -> None:
    """FT-31.4 an HTTP error, a glab error (not logged in) and a missing glab each fail as a HostError."""
    with pytest.raises(HostError, match=error):
        host(glab).repo_access(PROJECT)


def test_an_unreadable_glab_answer_is_a_host_error() -> None:
    """A cut or garbled body fails as a HostError (the page shows no feedback), not as a 500."""

    class Cut(FakeGlab):
        def run(
            self, argv: Sequence[str], cwd: Path, timeout_s: float, env: Mapping[str, str] | None = None
        ) -> CommandResult:
            return CommandResult(0, 'HTTP/2.0 200 OK\r\n\r\n[{"id": 1, "body": "unterminat', "")

    with pytest.raises(HostError, match="unreadable answer"):
        host(Cut({})).merge_request_comments(PROJECT, 7)


def test_git_and_glab_output_is_never_cut(tmp_path: Path) -> None:
    """Limo parses git and glab output, so the output cap shown to agents does not apply to them."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    big = "x" * (OUTPUT_LIMIT * 2)
    blob = subprocess.run(
        ["git", "hash-object", "-w", "--stdin"], cwd=tmp_path, input=big, text=True, capture_output=True
    ).stdout.strip()
    result = LocalExecutor().run(["git", "cat-file", "-p", blob], tmp_path, 10.0)
    assert result.stdout == big
