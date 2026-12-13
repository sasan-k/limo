import json
from pathlib import Path
from urllib.parse import unquote

import httpx
import pytest
from pydantic import SecretStr

from limo.hosts.github import GitHubHost
from limo.hosts.gitlab import GitLabHost
from limo.hosts.ports import (
    HostError,
    HostIssue,
    HostProject,
    IssueComment,
    LinkedWork,
    MergeRequestRef,
    MrChanges,
    MrStatus,
    RepoPermissions,
    ReviewComment,
)
from limo.hosts.repo_url import parse_repo
from limo.hosts.router import RoutedHost
from tests.fakes.host import FakeHost

pytestmark = pytest.mark.respx(assert_all_called=False)

HOSTS = ("github", "gitlab")
GH = "https://api.github.test"
GL = "https://gitlab.test/api/v4"
GH_REPO = f"{GH}/repos/acme/shop"
GL_PROJECT = f"{GL}/projects/acme%2Fshop"
FIXTURES = Path(__file__).parent / "fixtures"
VALID_URLS = (
    "https://example.com/acme/shop.git",
    "git@example.com:acme/shop.git",
    "ssh://git@example.com/acme/shop",
)
REVIEWS = {"merged": "reviews_none", "approved": "reviews_approved", "changes": "reviews_changes"}
APPROVALS = {"merged": "approvals_none", "approved": "approvals_approved", "changes": "approvals_none"}
NOTES = {"merged": "notes_none", "approved": "notes_none", "changes": "notes_changes"}
EXPECTED = {
    "merged": ("merged", False, []),
    "approved": ("open", True, []),
    "changes": ("open", False, [ReviewComment("11", "rename", "alice")]),
}


def fx(host: str, name: str) -> dict:
    return json.loads((FIXTURES / host / f"{name}.json").read_text())


def make_host(host_kind: str, token: bool = True):
    if host_kind == "github":
        return GitHubHost(SecretStr("limo-gh-token") if token else None, GH, 5.0)
    return GitLabHost(SecretStr("limo-gl-token") if token else None, GL, 5.0)


def project_for(host_kind: str, git_url: str = "https://example.com/acme/shop.git") -> HostProject:
    return HostProject("shop", git_url, host_kind)


def body_of(route) -> dict:
    return json.loads(route.calls.last.request.content)


def _register_status(respx_mock, host_kind: str, scenario: str) -> None:
    if host_kind == "github":
        pull = "pull_merged" if scenario == "merged" else "pull"
        respx_mock.get(f"{GH_REPO}/pulls/7").mock(return_value=httpx.Response(200, json=fx("github", pull)))
        respx_mock.get(f"{GH_REPO}/pulls/7/reviews").mock(
            return_value=httpx.Response(200, json=fx("github", REVIEWS[scenario]))
        )
        return
    mr = "mr_merged" if scenario == "merged" else "mr"
    respx_mock.get(f"{GL_PROJECT}/merge_requests/7").mock(
        return_value=httpx.Response(200, json=fx("gitlab", mr))
    )
    respx_mock.get(f"{GL_PROJECT}/merge_requests/7/approvals").mock(
        return_value=httpx.Response(200, json=fx("gitlab", APPROVALS[scenario]))
    )
    respx_mock.get(f"{GL_PROJECT}/merge_requests/7/notes?sort=asc&per_page=100&page=1").mock(
        return_value=httpx.Response(200, json=fx("gitlab", NOTES[scenario]))
    )
    respx_mock.get(f"{GL}/user").mock(return_value=httpx.Response(200, json=fx("gitlab", "user")))


def test_ft_18_1_github_opens_mr_and_enables_auto_merge(respx_mock):
    """FT-18.1 GitHub: open the MR, then enable auto-merge through GraphQL."""
    pull = fx("github", "pull")
    pulls = respx_mock.post(f"{GH_REPO}/pulls").mock(return_value=httpx.Response(201, json=pull))
    respx_mock.get(f"{GH_REPO}/pulls/7").mock(return_value=httpx.Response(200, json=pull))
    graphql = respx_mock.post(f"{GH}/graphql").mock(
        return_value=httpx.Response(200, json=fx("github", "graphql"))
    )
    host = make_host("github")
    project = project_for("github")

    ref = host.open_merge_request(project, "limo/TKT-1", "main", "TKT-1 (cart)")
    host.enable_auto_merge(project, 7)

    assert ref == MergeRequestRef(7, pull["html_url"])
    assert pulls.calls.last.request.headers["Authorization"] == "Bearer limo-gh-token"
    assert body_of(pulls)["head"] == "limo/TKT-1"
    assert body_of(pulls)["base"] == "main"
    gql = body_of(graphql)
    assert gql["variables"]["id"] == "PR_1"
    assert "enablePullRequestAutoMerge" in gql["query"]


def test_ft_18_2_gitlab_opens_mr_and_merges_when_pipeline_succeeds(respx_mock):
    """FT-18.2 GitLab: open the MR, then merge when the pipeline succeeds."""
    mr = fx("gitlab", "mr")
    create = respx_mock.post(f"{GL_PROJECT}/merge_requests").mock(return_value=httpx.Response(201, json=mr))
    merge = respx_mock.put(f"{GL_PROJECT}/merge_requests/7/merge").mock(
        return_value=httpx.Response(200, json=fx("gitlab", "empty"))
    )
    host = make_host("gitlab")
    project = project_for("gitlab")

    ref = host.open_merge_request(project, "limo/TKT-1", "main", "TKT-1 (cart)")
    host.enable_auto_merge(project, 7)

    assert ref == MergeRequestRef(7, mr["web_url"])
    assert create.calls.last.request.headers["Authorization"] == "Bearer limo-gl-token"
    assert body_of(create)["source_branch"] == "limo/TKT-1"
    assert body_of(create)["target_branch"] == "main"
    assert body_of(merge)["merge_when_pipeline_succeeds"] is True


@pytest.mark.parametrize("host_kind", HOSTS)
@pytest.mark.parametrize("scenario", list(EXPECTED))
def test_ft_18_3_mr_status_merged_approved_and_change_requests(respx_mock, host_kind, scenario):
    """FT-18.3 MR status: merged, approved, and change-request cases (each with its author)."""
    _register_status(respx_mock, host_kind, scenario)
    state, approved, change_requests = EXPECTED[scenario]

    status = make_host(host_kind).merge_request_status(project_for(host_kind), 7)

    assert status == MrStatus(state, approved, change_requests)


@pytest.mark.parametrize("host_kind", HOSTS)
def test_ft_18_4_issue_create_and_status_replaces_old_limo_label(respx_mock, host_kind):
    """FT-18.4 Issue create, then status change keeps unrelated labels."""
    host = make_host(host_kind)
    project = project_for(host_kind)
    if host_kind == "github":
        respx_mock.post(f"{GH_REPO}/issues").mock(
            return_value=httpx.Response(201, json=fx("github", "issue"))
        )
        respx_mock.get(f"{GH_REPO}/issues/3/labels").mock(
            return_value=httpx.Response(200, json=fx("github", "labels"))
        )
        delete = respx_mock.delete(f"{GH_REPO}/issues/3/labels/limo:todo").mock(
            return_value=httpx.Response(200, json=[])
        )
        add = respx_mock.post(f"{GH_REPO}/issues/3/labels").mock(
            return_value=httpx.Response(200, json=fx("github", "labels"))
        )
    else:
        respx_mock.post(f"{GL_PROJECT}/issues").mock(
            return_value=httpx.Response(201, json=fx("gitlab", "issue"))
        )
        respx_mock.get(f"{GL_PROJECT}/issues/3").mock(
            return_value=httpx.Response(200, json=fx("gitlab", "issue"))
        )
        put = respx_mock.put(f"{GL_PROJECT}/issues/3").mock(
            return_value=httpx.Response(200, json=fx("gitlab", "empty"))
        )

    ref = host.create_issue(project, "TKT-1: Cart shows a total")
    host.set_issue_status(project, 3, "planned")

    assert ref.number == 3
    if host_kind == "github":
        assert delete.call_count == 1
        deleted = unquote(str(delete.calls.last.request.url))
        assert deleted.endswith("limo:todo")
        assert "bug" not in deleted
        assert body_of(add) == {"labels": ["agent:planned"]}
    else:
        assert body_of(put) == {"add_labels": "agent:planned", "remove_labels": "limo:todo"}


@pytest.mark.parametrize("host_kind", HOSTS)
def test_ft_18_5_title_and_label_updates(respx_mock, host_kind):
    """FT-18.5 Set issue title and add a label."""
    host = make_host(host_kind)
    project = project_for(host_kind)
    if host_kind == "github":
        patch = respx_mock.patch(f"{GH_REPO}/issues/3").mock(
            return_value=httpx.Response(200, json=fx("github", "issue"))
        )
        labels = respx_mock.post(f"{GH_REPO}/issues/3/labels").mock(
            return_value=httpx.Response(200, json=fx("github", "labels"))
        )
        host.set_issue_title(project, 3, "TKT-1: New")
        host.add_issue_label(project, 3, "factory:needs-human")
        assert body_of(patch) == {"title": "TKT-1: New"}
        assert body_of(labels) == {"labels": ["factory:needs-human"]}
    else:
        put = respx_mock.put(f"{GL_PROJECT}/issues/3").mock(
            return_value=httpx.Response(200, json=fx("gitlab", "empty"))
        )
        host.set_issue_title(project, 3, "TKT-1: New")
        host.add_issue_label(project, 3, "factory:needs-human")
        first, second = (json.loads(call.request.content) for call in put.calls)
        assert first == {"title": "TKT-1: New"}
        assert second == {"add_labels": "factory:needs-human"}


@pytest.mark.parametrize("host_kind", HOSTS)
def test_ft_18_6_comment_and_list_mark_own_comments(respx_mock, host_kind):
    """FT-18.6 Post a comment; list comments, marking Limo's own and skipping system notes."""
    host = make_host(host_kind)
    project = project_for(host_kind)
    respx_mock.get(f"{GH if host_kind == 'github' else GL}/user").mock(
        return_value=httpx.Response(200, json=fx(host_kind, "user"))
    )
    if host_kind == "github":
        post = respx_mock.post(f"{GH_REPO}/issues/3/comments").mock(
            return_value=httpx.Response(201, json=fx("github", "empty"))
        )
        respx_mock.get(f"{GH_REPO}/issues/3/comments").mock(
            return_value=httpx.Response(200, json=fx("github", "comments"))
        )
    else:
        post = respx_mock.post(f"{GL_PROJECT}/issues/3/notes").mock(
            return_value=httpx.Response(201, json=fx("gitlab", "empty"))
        )
        respx_mock.get(f"{GL_PROJECT}/issues/3/notes?sort=asc&per_page=100&page=1").mock(
            return_value=httpx.Response(200, json=fx("gitlab", "notes"))
        )

    host.comment_issue(project, 3, "hi")
    comments = host.issue_comments(project, 3)

    assert body_of(post) == {"body": "hi"}
    assert comments == [IssueComment("21", "hi", True), IssueComment("22", "done", False)]


@pytest.mark.parametrize("host_kind", HOSTS)
def test_ft_18_7_external_failures_raise_host_error_without_token(respx_mock, host_kind):
    """FT-18.7 HTTP errors and transport errors become HostError without the token in the message."""
    host = make_host(host_kind)
    project = project_for(host_kind)
    if host_kind == "github":
        respx_mock.post(f"{GH_REPO}/pulls").mock(
            return_value=httpx.Response(422, json={"message": "Validation Failed"})
        )
        respx_mock.get(f"{GH_REPO}/pulls/7").mock(
            return_value=httpx.Response(404, json={"message": "Not Found"})
        )
        respx_mock.post(f"{GH_REPO}/issues").mock(return_value=httpx.Response(500, json={}))
        respx_mock.post(f"{GH_REPO}/issues/3/comments").mock(side_effect=httpx.ConnectError("boom"))
        respx_mock.get(f"{GH_REPO}/issues/3/comments").mock(side_effect=httpx.ConnectError("boom"))
    else:
        respx_mock.post(f"{GL_PROJECT}/merge_requests").mock(
            return_value=httpx.Response(422, json={"message": "Validation Failed"})
        )
        respx_mock.get(f"{GL_PROJECT}/merge_requests/7").mock(
            return_value=httpx.Response(404, json={"message": "Not Found"})
        )
        respx_mock.post(f"{GL_PROJECT}/issues").mock(return_value=httpx.Response(500, json={}))
        respx_mock.post(f"{GL_PROJECT}/issues/3/notes").mock(side_effect=httpx.ConnectError("boom"))
        respx_mock.get(f"{GL_PROJECT}/issues/3/notes?sort=asc&per_page=100&page=1").mock(
            side_effect=httpx.ConnectError("boom")
        )
        respx_mock.get(f"{GL}/user").mock(return_value=httpx.Response(200, json=fx("gitlab", "user")))
    calls = [
        lambda: host.open_merge_request(project, "limo/TKT-1", "main", "TKT-1 (cart)"),
        lambda: host.merge_request_status(project, 7),
        lambda: host.create_issue(project, "TKT-1: Cart shows a total"),
        lambda: host.comment_issue(project, 3, "hi"),
        lambda: host.issue_comments(project, 3),
    ]

    for call in calls:
        with pytest.raises(HostError) as error:
            call()
        assert "limo-gh-token" not in str(error.value)
        assert "limo-gl-token" not in str(error.value)


@pytest.mark.parametrize("host_kind", HOSTS)
def test_ft_18_8_missing_token_fails_before_any_http_call(respx_mock, host_kind):
    """FT-18.8 A missing token is an invalid state: HostError and no HTTP call."""
    route = respx_mock.route().mock(return_value=httpx.Response(200, json={}))
    host = make_host(host_kind, token=False)

    with pytest.raises(HostError, match="token not configured"):
        host.open_merge_request(project_for(host_kind), "limo/TKT-1", "main", "TKT-1 (cart)")

    assert not route.called


@pytest.mark.parametrize("host_kind", HOSTS)
@pytest.mark.parametrize("git_url", VALID_URLS)
def test_ft_18_9_valid_git_urls_parse_to_owner_repo(host_kind, git_url):
    """FT-18.9 The three supported git URL forms parse to owner/repo."""
    assert parse_repo(git_url) == "acme/shop"


@pytest.mark.parametrize("host_kind", HOSTS)
def test_ft_18_9_file_url_is_rejected(respx_mock, host_kind):
    """FT-18.9 A file URL is rejected as unsupported before any HTTP call."""
    route = respx_mock.route().mock(return_value=httpx.Response(200, json={}))
    host = make_host(host_kind)

    with pytest.raises(HostError, match="unsupported git url"):
        host.open_merge_request(
            project_for(host_kind, "file:///tmp/shop.git"), "limo/TKT-1", "main", "TKT-1 (cart)"
        )

    assert not route.called
    with pytest.raises(HostError, match="unsupported git url"):
        parse_repo("file:///tmp/shop.git")


@pytest.mark.parametrize("host_kind", HOSTS)
def test_find_merge_request_by_branch(respx_mock, host_kind):
    """find_merge_request returns the MR/PR whose source is the branch (any state), or None."""
    if host_kind == "github":
        url, item = f"{GH_REPO}/pulls", fx("github", "pull")
        expected = MergeRequestRef(7, item["html_url"])
        query = {"head": "acme:limo/TKT-1", "state": "all"}
    else:
        url, item = f"{GL_PROJECT}/merge_requests", fx("gitlab", "mr")
        expected = MergeRequestRef(item["iid"], item["web_url"])
        query = {"source_branch": "limo/TKT-1"}
    found = respx_mock.get(url, params=query).mock(return_value=httpx.Response(200, json=[item]))
    host = make_host(host_kind)
    assert host.find_merge_request(project_for(host_kind), "limo/TKT-1") == expected
    assert found.called
    respx_mock.get(url, params=query).mock(return_value=httpx.Response(200, json=[]))
    assert host.find_merge_request(project_for(host_kind), "limo/TKT-1") is None


def test_ft_18_10_router_picks_adapter_by_kind():
    """FT-18.10 RoutedHost delegates by project kind; unknown kinds are rejected."""
    github_fake = FakeHost()
    gitlab_fake = FakeHost()
    routed = RoutedHost(github=github_fake, gitlab=gitlab_fake)

    routed.create_issue(project_for("github"), "A")
    routed.create_issue(project_for("gitlab"), "B")

    assert github_fake.calls == [("create_issue", "A")]
    assert gitlab_fake.calls == [("create_issue", "B")]
    with pytest.raises(HostError, match="unknown repo host"):
        routed.create_issue(project_for("bitbucket"), "C")


GH_ACCESS = {
    "push": {"permissions": {"admin": False, "push": True, "pull": True}},
    "read": {"permissions": {"push": False, "pull": True}},
}
GL_ACCESS = {
    "push": {"permissions": {"project_access": None, "group_access": {"access_level": 30}}},
    "read": {"permissions": {"project_access": {"access_level": 20}, "group_access": None}},
}


@pytest.mark.parametrize("host_kind", HOSTS)
@pytest.mark.parametrize("level", ["push", "read"])
def test_repo_access_reports_push_permission(respx_mock, host_kind, level):
    """repo_access says whether the token may push: GitHub `permissions.push`, GitLab access level >= 30."""
    url, body = (GH_REPO, GH_ACCESS[level]) if host_kind == "github" else (GL_PROJECT, GL_ACCESS[level])
    route = respx_mock.get(url).mock(return_value=httpx.Response(200, json=body))
    assert make_host(host_kind).repo_access(project_for(host_kind)) == RepoPermissions(
        can_push=level == "push"
    )
    assert route.called


@pytest.mark.parametrize("host_kind", HOSTS)
def test_repo_access_not_found_is_host_error(respx_mock, host_kind):
    """A repo the token cannot see is a HostError naming the status, never the token."""
    respx_mock.get(GH_REPO if host_kind == "github" else GL_PROJECT).mock(return_value=httpx.Response(404))
    with pytest.raises(HostError, match="404"):
        make_host(host_kind).repo_access(project_for(host_kind))


def test_gitlab_mr_comments_keep_every_human_note_but_none_of_limos(respx_mock):
    """With glab Limo comments as the user: the user's own notes count, Limo's marked replies and system notes
    do not; a reply is posted as a note."""
    notes = [
        {"id": 1, "body": "added 1 commit", "system": True, "author": {"username": "me"}},
        {"id": 2, "body": "Split layout.md per module", "system": False, "author": {"username": "me"}},
        {
            "id": 3,
            "body": "<!-- limo -->\nPushed review fixes",
            "system": False,
            "author": {"username": "me"},
        },
        {"id": 4, "body": "api.md misses /orders", "system": False, "author": {"username": "bob"}},
    ]
    respx_mock.get(f"{GL_PROJECT}/merge_requests/7/notes?sort=asc&per_page=100&page=1").mock(
        return_value=httpx.Response(200, json=notes)
    )
    post = respx_mock.post(f"{GL_PROJECT}/merge_requests/7/notes").mock(
        return_value=httpx.Response(201, json={"id": 5})
    )
    host = make_host("gitlab")

    comments = host.merge_request_comments(project_for("gitlab"), 7)
    host.comment_merge_request(project_for("gitlab"), 7, "<!-- limo -->\ndone")

    assert comments == [
        ReviewComment("2", "Split layout.md per module", "me"),
        ReviewComment("4", "api.md misses /orders", "bob"),
    ]
    assert body_of(post) == {"body": "<!-- limo -->\ndone"}


def test_github_pr_comments_merge_reviews_conversation_and_line_comments_in_time_order(respx_mock):
    reviews = [
        {
            "id": 9,
            "body": "Rename the Shape section",
            "state": "COMMENTED",
            "submitted_at": "2026-12-06T10:05:00Z",
            "user": {"login": "rev"},
        },
        {"id": 10, "body": "", "state": "APPROVED", "submitted_at": "2026-12-06T10:09:00Z"},
    ]
    comments = [
        {
            "id": 31,
            "body": "stack.md: Python 3.12, not 3.11",
            "created_at": "2026-12-06T10:01:00Z",
            "user": {"login": "ann"},
        },
        {"id": 32, "body": "<!-- limo -->\nPushed review fixes", "created_at": "2026-12-06T10:07:00Z"},
    ]
    inline = [
        {
            "id": 41,
            "body": "Log the order id here",
            "path": "app/orders.py",
            "line": 42,
            "created_at": "2026-12-06T10:06:00Z",
            "user": {"login": "rev"},
        },
        {"id": 42, "body": "<!-- limo -->\nDone", "path": "app/orders.py", "line": 42, "created_at": "x"},
    ]
    respx_mock.get(f"{GH_REPO}/pulls/7/reviews").mock(return_value=httpx.Response(200, json=reviews))
    respx_mock.get(f"{GH_REPO}/issues/7/comments").mock(return_value=httpx.Response(200, json=comments))
    respx_mock.get(f"{GH_REPO}/pulls/7/comments?per_page=100").mock(
        return_value=httpx.Response(200, json=inline)
    )
    post = respx_mock.post(f"{GH_REPO}/issues/7/comments").mock(
        return_value=httpx.Response(201, json={"id": 33})
    )
    host = make_host("github")

    found = host.merge_request_comments(project_for("github"), 7)
    host.comment_merge_request(project_for("github"), 7, "<!-- limo -->\ndone")

    assert found == [
        ReviewComment("31", "stack.md: Python 3.12, not 3.11", "ann"),
        ReviewComment("r9", "Rename the Shape section", "rev"),
        ReviewComment("c41", "`app/orders.py:42` Log the order id here", "rev"),
    ]
    assert body_of(post) == {"body": "<!-- limo -->\ndone"}


def test_gitlab_request_review_adds_the_commenters_as_reviewers(respx_mock):
    """The signed-in user is skipped; reviewers already on the MR stay; ids go comma-separated."""
    respx_mock.get(f"{GL}/user").mock(return_value=httpx.Response(200, json=fx("gitlab", "user")))
    respx_mock.get(f"{GL_PROJECT}/merge_requests/7").mock(
        return_value=httpx.Response(200, json={"reviewers": [{"id": 5}]})
    )
    respx_mock.get(f"{GL}/users?username=bob").mock(return_value=httpx.Response(200, json=[{"id": 9}]))
    put = respx_mock.put(f"{GL_PROJECT}/merge_requests/7").mock(return_value=httpx.Response(200, json={}))

    asked = make_host("gitlab").request_review(project_for("gitlab"), 7, ["bob", "limo-bot", "bob"])

    assert asked == ["bob"]
    assert body_of(put) == {"reviewer_ids": "5,9"}


def test_github_request_review_re_requests_the_commenters(respx_mock):
    respx_mock.get(f"{GH}/user").mock(return_value=httpx.Response(200, json=fx("github", "user")))
    post = respx_mock.post(f"{GH_REPO}/pulls/7/requested_reviewers").mock(
        return_value=httpx.Response(201, json={})
    )

    asked = make_host("github").request_review(project_for("github"), 7, ["limo-bot", "ann", "rev"])

    assert asked == ["ann", "rev"]
    assert body_of(post) == {"reviewers": ["ann", "rev"]}


def test_gitlab_update_merge_request_sets_description_labels_and_assignee(respx_mock):
    respx_mock.get(f"{GL}/user").mock(return_value=httpx.Response(200, json=fx("gitlab", "user")))
    respx_mock.get(f"{GL}/users?username=limo-bot").mock(return_value=httpx.Response(200, json=[{"id": 4}]))
    put = respx_mock.put(f"{GL_PROJECT}/merge_requests/7").mock(return_value=httpx.Response(200, json={}))
    changes = MrChanges(
        description="Snapshot\n\nRefs #12",
        title="feat(authz): Snapshot",
        labels=("type::docs", "area::authz"),
        assignee="me",
    )

    make_host("gitlab").update_merge_request(project_for("gitlab"), 7, changes)

    assert body_of(put) == {
        "description": "Snapshot\n\nRefs #12",
        "title": "feat(authz): Snapshot",
        "add_labels": "type::docs,area::authz",
        "assignee_id": 4,
    }


def test_github_update_merge_request_sets_body_labels_and_assignee(respx_mock):
    patch = respx_mock.patch(f"{GH_REPO}/pulls/7").mock(return_value=httpx.Response(200, json={}))
    labels = respx_mock.post(f"{GH_REPO}/issues/7/labels").mock(return_value=httpx.Response(200, json=[]))
    assignees = respx_mock.post(f"{GH_REPO}/issues/7/assignees").mock(
        return_value=httpx.Response(201, json={})
    )
    changes = MrChanges(
        description="Snapshot", title="docs(api): Snapshot", labels=("docs",), assignee="@ann"
    )

    make_host("github").update_merge_request(project_for("github"), 7, changes)

    assert body_of(patch) == {"body": "Snapshot", "title": "docs(api): Snapshot"}
    assert body_of(labels) == {"labels": ["docs"]}
    assert body_of(assignees) == {"assignees": ["ann"]}


def test_gitlab_reads_every_page_of_mr_notes(respx_mock):
    """A long MR: the newest comment is on the second page of notes and is still read."""

    def note(i: int, body: str) -> dict[str, object]:
        return {"id": i, "body": body, "system": False, "author": {"username": "rev"}}

    path = f"{GL_PROJECT}/merge_requests/7/notes?sort=asc&per_page=100"
    respx_mock.get(f"{path}&page=1").mock(
        return_value=httpx.Response(200, json=[note(i, f"old {i}") for i in range(100)])
    )
    respx_mock.get(f"{path}&page=2").mock(
        return_value=httpx.Response(200, json=[note(100, "there are conflicting files")])
    )
    comments = make_host("gitlab").merge_request_comments(project_for("gitlab"), 7)
    assert len(comments) == 101
    assert comments[-1].body == "there are conflicting files"


@pytest.mark.parametrize("host_kind", HOSTS)
def test_a_host_error_keeps_the_hosts_reason(respx_mock, host_kind):
    """A refusal carries the host's own message (why auto-merge was refused), cut short, never the token."""
    host = make_host(host_kind)
    project = project_for(host_kind)
    reason = {"message": "405 Method Not Allowed: approvals   required " + "x" * 400}
    if host_kind == "github":
        respx_mock.get(f"{GH_REPO}/pulls/7").mock(return_value=httpx.Response(405, json=reason))
    else:
        respx_mock.put(f"{GL_PROJECT}/merge_requests/7/merge").mock(
            return_value=httpx.Response(405, json=reason)
        )
    with pytest.raises(HostError) as error:
        host.enable_auto_merge(project, 7)
    assert "405: 405 Method Not Allowed: approvals required x" in str(error.value)
    assert len(str(error.value)) < 400
    assert "limo-gh-token" not in str(error.value) and "limo-gl-token" not in str(error.value)


def test_github_get_issue_reads_text_labels_and_human_comments(respx_mock):
    host = make_host("github")
    respx_mock.get(f"{GH_REPO}/issues/7").mock(
        return_value=httpx.Response(
            200,
            json={
                "number": 7,
                "html_url": "https://github.com/acme/shop/issues/7",
                "title": "List posts",
                "body": "Readers want posts.",
                "state": "open",
                "labels": [{"name": "feature"}],
            },
        )
    )
    respx_mock.get(f"{GH_REPO}/issues/7/comments?per_page=100").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 1, "body": "Newest first", "user": {"login": "alice"}},
                {"id": 2, "body": "<!-- agent -->\nstatus", "user": {"login": "bot"}},
                {"id": 3, "body": " ", "user": {"login": "bob"}},
            ],
        )
    )

    issue = host.get_issue(project_for("github"), 7)

    assert issue == HostIssue(
        7,
        "https://github.com/acme/shop/issues/7",
        "List posts",
        "Readers want posts.",
        "open",
        ("feature",),
        (ReviewComment("1", "Newest first", "alice"),),
    )


def test_github_get_issue_refuses_a_pull_request(respx_mock):
    host = make_host("github")
    respx_mock.get(f"{GH_REPO}/issues/8").mock(
        return_value=httpx.Response(
            200,
            json={
                "number": 8,
                "html_url": "u",
                "title": "t",
                "body": "",
                "state": "open",
                "pull_request": {},
            },
        )
    )

    with pytest.raises(HostError, match="pull request"):
        host.get_issue(project_for("github"), 8)


def test_gitlab_get_issue_reads_text_labels_and_human_notes(respx_mock):
    host = make_host("gitlab")
    respx_mock.get(f"{GL_PROJECT}/issues/7").mock(
        return_value=httpx.Response(
            200,
            json={
                "iid": 7,
                "web_url": "https://gitlab.test/acme/shop/-/issues/7",
                "title": "List posts",
                "description": None,
                "state": "closed",
                "labels": ["feature"],
            },
        )
    )
    respx_mock.get(f"{GL_PROJECT}/issues/7/notes?sort=asc&per_page=100&page=1").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 1, "body": "Newest first", "system": False, "author": {"username": "alice"}},
                {"id": 2, "body": "changed the title", "system": True, "author": {"username": "alice"}},
            ],
        )
    )

    issue = host.get_issue(project_for("gitlab"), 7)

    assert issue.body == ""
    assert issue.state == "closed"
    assert issue.labels == ("feature",)
    assert issue.comments == (ReviewComment("1", "Newest first", "alice"),)


@pytest.mark.parametrize("host_kind", HOSTS)
def test_issue_comment_returns_its_id_and_can_be_edited(respx_mock, host_kind):
    host = make_host(host_kind)
    project = project_for(host_kind)
    if host_kind == "github":
        respx_mock.post(f"{GH_REPO}/issues/3/comments").mock(
            return_value=httpx.Response(201, json={"id": 55})
        )
        edit = respx_mock.patch(f"{GH_REPO}/issues/comments/55").mock(
            return_value=httpx.Response(200, json={})
        )
    else:
        respx_mock.post(f"{GL_PROJECT}/issues/3/notes").mock(
            return_value=httpx.Response(201, json={"id": 55})
        )
        edit = respx_mock.put(f"{GL_PROJECT}/issues/3/notes/55").mock(
            return_value=httpx.Response(200, json={})
        )

    cid = host.comment_issue(project, 3, "first")
    host.edit_issue_comment(project, 3, cid, "second")

    assert cid == "55"
    assert body_of(edit) == {"body": "second"}


def test_github_add_sub_issue_posts_the_childs_id(respx_mock):
    host = make_host("github")
    respx_mock.get(f"{GH_REPO}/issues/9").mock(
        return_value=httpx.Response(200, json={"id": 9009, "number": 9})
    )
    post = respx_mock.post(f"{GH_REPO}/issues/4/sub_issues").mock(return_value=httpx.Response(201, json={}))

    host.add_sub_issue(project_for("github"), 4, 9)

    assert body_of(post) == {"sub_issue_id": 9009}


def test_gitlab_add_sub_issue_links_the_issues(respx_mock):
    host = make_host("gitlab")
    respx_mock.get(GL_PROJECT).mock(return_value=httpx.Response(200, json={"id": 77}))
    post = respx_mock.post(f"{GL_PROJECT}/issues/4/links").mock(return_value=httpx.Response(201, json={}))

    host.add_sub_issue(project_for("gitlab"), 4, 9)

    assert body_of(post) == {"target_project_id": 77, "target_issue_iid": 9}


@pytest.mark.parametrize("host_kind", HOSTS)
def test_close_issue(respx_mock, host_kind):
    host = make_host(host_kind)
    if host_kind == "github":
        route = respx_mock.patch(f"{GH_REPO}/issues/4").mock(return_value=httpx.Response(200, json={}))
        expected = {"state": "closed", "state_reason": "completed"}
    else:
        route = respx_mock.put(f"{GL_PROJECT}/issues/4").mock(return_value=httpx.Response(200, json={}))
        expected = {"state_event": "close"}

    host.close_issue(project_for(host_kind), 4)

    assert body_of(route) == expected


@pytest.mark.parametrize("host_kind", HOSTS)
def test_clear_issue_status_removes_only_the_engines_labels(respx_mock, host_kind):
    host = make_host(host_kind)
    if host_kind == "github":
        respx_mock.get(f"{GH_REPO}/issues/4/labels").mock(
            return_value=httpx.Response(200, json=[{"name": "agent:todo"}, {"name": "bug"}])
        )
        gone = respx_mock.delete(f"{GH_REPO}/issues/4/labels/agent:todo").mock(
            return_value=httpx.Response(200, json=[])
        )
    else:
        respx_mock.get(f"{GL_PROJECT}/issues/4").mock(
            return_value=httpx.Response(200, json={"labels": ["agent:todo", "limo:built", "bug"]})
        )
        gone = respx_mock.put(f"{GL_PROJECT}/issues/4").mock(return_value=httpx.Response(200, json={}))

    host.clear_issue_status(project_for(host_kind), 4)

    assert gone.called
    if host_kind == "gitlab":
        assert body_of(gone) == {"remove_labels": "agent:todo,limo:built"}


def test_github_linked_work_reads_closing_prs_and_linked_branches(respx_mock):
    host = make_host("github")
    route = respx_mock.post(f"{GH}/graphql").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": {
                    "repository": {
                        "issue": {
                            "closedByPullRequestsReferences": {
                                "nodes": [
                                    {
                                        "number": 9,
                                        "url": "https://github.com/acme/shop/pull/9",
                                        "headRefName": "7-tax",
                                        "state": "OPEN",
                                        "headRepository": {"nameWithOwner": "acme/shop"},
                                    },
                                    {
                                        "number": 10,
                                        "url": "u",
                                        "headRefName": "fork-tax",
                                        "state": "OPEN",
                                        "headRepository": {"nameWithOwner": "someone/shop"},
                                    },
                                ]
                            },
                            "linkedBranches": {
                                "nodes": [{"ref": {"name": "7-tax"}}, {"ref": {"name": "7-more"}}]
                            },
                        }
                    }
                }
            },
        )
    )

    work = host.linked_work(project_for("github"), 7)

    assert work == [LinkedWork("7-tax", 9, "https://github.com/acme/shop/pull/9"), LinkedWork("7-more")]
    assert body_of(route)["variables"] == {"owner": "acme", "name": "shop", "number": 7}


def test_gitlab_linked_work_reads_related_mrs_and_issue_branches(respx_mock):
    host = make_host("gitlab")
    respx_mock.get(f"{GL_PROJECT}/issues/7/related_merge_requests").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "iid": 3,
                    "web_url": "w3",
                    "source_branch": "7-tax",
                    "state": "opened",
                    "source_project_id": 1,
                    "target_project_id": 1,
                },
                {
                    "iid": 4,
                    "web_url": "w4",
                    "source_branch": "old",
                    "state": "merged",
                    "source_project_id": 1,
                    "target_project_id": 1,
                },
                {
                    "iid": 5,
                    "web_url": "w5",
                    "source_branch": "fork",
                    "state": "opened",
                    "source_project_id": 2,
                    "target_project_id": 1,
                },
            ],
        )
    )
    respx_mock.get(f"{GL_PROJECT}/repository/branches?search=%5E7-").mock(
        return_value=httpx.Response(200, json=[{"name": "7-tax"}, {"name": "7-docs"}])
    )

    work = host.linked_work(project_for("gitlab"), 7)

    assert work == [LinkedWork("7-tax", 3, "w3"), LinkedWork("7-docs")]


@pytest.mark.parametrize("state", ["clean", "blocked"])
def test_github_merges_a_clean_pr_that_refuses_auto_merge(respx_mock, state):
    """GitHub will not set auto-merge on a PR that can merge now ("clean status"): it is merged instead;
    any other refusal is still an error."""
    pull = fx("github", "pull") | {"mergeable_state": state}
    respx_mock.get(f"{GH_REPO}/pulls/7").mock(return_value=httpx.Response(200, json=pull))
    errors = {"errors": [{"message": "Pull request is in clean status"}]}
    respx_mock.post(f"{GH}/graphql").mock(return_value=httpx.Response(200, json=errors))
    merge = respx_mock.put(f"{GH_REPO}/pulls/7/merge").mock(
        return_value=httpx.Response(200, json={"merged": True})
    )
    host = make_host("github")
    if state == "clean":
        assert host.enable_auto_merge(project_for("github"), 7) == "merged"
        assert body_of(merge)["merge_method"] == "merge"
    else:
        with pytest.raises(HostError, match="clean status"):
            host.enable_auto_merge(project_for("github"), 7)
        assert not merge.called


def test_gitlab_reports_an_mr_merged_at_once(respx_mock):
    """GitLab merges at once an MR whose pipeline already passed: that is reported, not 'on'."""
    respx_mock.put(f"{GL_PROJECT}/merge_requests/7/merge").mock(
        return_value=httpx.Response(200, json={"state": "merged"})
    )
    assert make_host("gitlab").enable_auto_merge(project_for("gitlab"), 7) == "merged"


def test_gitlab_diff_notes_say_which_file_and_line_they_point_at(respx_mock):
    notes = [
        {
            "id": 7,
            "body": "Validate the quantity",
            "system": False,
            "author": {"username": "rev"},
            "position": {"new_path": "app/cart.py", "new_line": 12, "old_path": "app/cart.py"},
        },
        {"id": 8, "body": "Looks fine otherwise", "system": False, "author": {"username": "rev"}},
    ]
    respx_mock.get(f"{GL_PROJECT}/merge_requests/7/notes?sort=asc&per_page=100&page=1").mock(
        return_value=httpx.Response(200, json=notes)
    )
    comments = make_host("gitlab").merge_request_comments(project_for("gitlab"), 7)
    assert [c.body for c in comments] == ["`app/cart.py:12` Validate the quantity", "Looks fine otherwise"]


def test_gitlab_retries_the_failed_head_pipeline_only(respx_mock):
    host, project = make_host("gitlab"), project_for("gitlab")
    mr = respx_mock.get(f"{GL_PROJECT}/merge_requests/7")
    retry = respx_mock.post(f"{GL_PROJECT}/pipelines/55/retry").mock(
        return_value=httpx.Response(201, json={"id": 55})
    )
    mr.mock(return_value=httpx.Response(200, json={"head_pipeline": {"id": 55, "status": "failed"}}))
    assert host.retry_pipeline(project, 7) is True
    assert retry.call_count == 1
    mr.mock(return_value=httpx.Response(200, json={"head_pipeline": {"id": 55, "status": "success"}}))
    assert host.retry_pipeline(project, 7) is False
    assert retry.call_count == 1


def test_github_reruns_the_failed_jobs_of_the_head_commit(respx_mock):
    host, project = make_host("github"), project_for("github")
    respx_mock.get(f"{GH_REPO}/pulls/7").mock(return_value=httpx.Response(200, json={"head": {"sha": "abc"}}))
    respx_mock.get(f"{GH_REPO}/actions/runs?head_sha=abc&status=failure").mock(
        return_value=httpx.Response(200, json={"workflow_runs": [{"id": 9}]})
    )
    rerun = respx_mock.post(f"{GH_REPO}/actions/runs/9/rerun-failed-jobs").mock(
        return_value=httpx.Response(201)
    )
    assert host.retry_pipeline(project, 7) is True
    assert rerun.call_count == 1
