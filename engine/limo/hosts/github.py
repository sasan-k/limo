import json
from typing import Any, Literal
from urllib.parse import quote

from limo.hosts.http import HttpHost
from limo.hosts.ports import (
    OWN_MARKS,
    CiState,
    HostError,
    HostIssue,
    HostProject,
    IssueComment,
    IssueRef,
    LinkedWork,
    MergeRequestRef,
    MrChanges,
    MrStatus,
    RepoPermissions,
    ReviewComment,
    host_reason,
    unique_work,
)

_LIMO_PREFIX = "agent:"  # issue status label
_OLD_PREFIX = "limo:"  # the label prefix before 2026-12-06, removed on the next status change
_CHECK_FAILED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}


_LINKED = """query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) { issue(number: $number) {
    closedByPullRequestsReferences(first: 10, includeClosedPrs: false) {
      nodes { number url headRefName state headRepository { nameWithOwner } } }
    linkedBranches(first: 10) { nodes { ref { name } } } } } }"""


def _login(item: dict[str, Any]) -> str:
    return str((item.get("user") or {}).get("login") or "")  # a deleted account has no user


def _on_line(comment: dict[str, Any]) -> str:
    """A comment on a line of the diff, with where it points: `path:line` before its text."""
    body = str(comment.get("body") or "")
    if not body.strip() or body.startswith(OWN_MARKS):
        return body
    line = comment.get("line") or comment.get("original_line")
    where = f"{comment.get('path')}:{line}" if line else str(comment.get("path") or "")
    return f"`{where}` {body}" if where else body


class GitHubHost(HttpHost):
    label = "github"
    user_field = "login"
    login_hint = "; set GITHUB_TOKEN"

    def _auth_headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}

    def open_merge_request(self, project: HostProject, branch: str, base: str, title: str) -> MergeRequestRef:
        data = self._request(
            "POST", f"/repos/{self._repo(project)}/pulls", {"title": title, "head": branch, "base": base}
        )
        return MergeRequestRef(number=data["number"], url=data["html_url"])

    def repo_access(self, project: HostProject) -> RepoPermissions:
        data = self._request("GET", f"/repos/{self._repo(project)}")
        return RepoPermissions(can_push=bool((data.get("permissions") or {}).get("push")))

    def find_merge_request(self, project: HostProject, branch: str) -> MergeRequestRef | None:
        owner = self._repo(project).split("/")[0]
        head = quote(f"{owner}:{branch}", safe="")
        pulls = self._request("GET", f"/repos/{self._repo(project)}/pulls?head={head}&state=all")
        return MergeRequestRef(number=pulls[0]["number"], url=pulls[0]["html_url"]) if pulls else None

    def enable_auto_merge(self, project: HostProject, number: int) -> str:
        pull = self._request("GET", f"/repos/{self._repo(project)}/pulls/{number}")
        query = (
            "mutation($id: ID!) { enablePullRequestAutoMerge("
            "input: {pullRequestId: $id, mergeMethod: MERGE}) { clientMutationId } }"
        )
        result = self._request("POST", "/graphql", {"query": query, "variables": {"id": pull["node_id"]}})
        if not result.get("errors"):
            return "on"
        if pull.get("mergeable_state") == "clean":
            # GitHub refuses auto-merge on a PR that can merge now ("clean status": checks green, reviews
            # met, or a branch with no protection rules): merging it is what auto-merge would do
            merge = f"/repos/{self._repo(project)}/pulls/{number}/merge"
            self._request("PUT", merge, {"merge_method": "merge"})
            return "merged"
        # e.g. auto-merge not allowed in the repo's settings
        raise HostError(f"github POST /graphql failed{host_reason(json.dumps(result['errors'][0]))}")

    def merge_request_status(self, project: HostProject, number: int) -> MrStatus:
        base = f"/repos/{self._repo(project)}/pulls/{number}"
        pull = self._request("GET", base)
        reviews = self._request("GET", f"{base}/reviews")
        state: Literal["open", "merged", "closed"]
        if pull["merged"]:
            state = "merged"
        elif pull["state"] == "open":
            state = "open"
        else:
            state = "closed"
        approved = any(review["state"] == "APPROVED" for review in reviews)
        changes = [
            ReviewComment(str(review["id"]), review["body"], _login(review))
            for review in reviews
            if review["state"] == "CHANGES_REQUESTED"
        ]
        sha = str((pull.get("head") or {}).get("sha") or "")
        ci, failed = self._checks(project, sha) if sha and state == "open" else ("none", ())
        return MrStatus(
            state=state,
            approved=approved,
            change_requests=changes,
            head_sha=sha,
            ci=ci,
            ci_failed=failed,
            auto_merge=pull.get("auto_merge") is not None,
        )

    def retry_pipeline(self, project: HostProject, number: int) -> bool:
        repo = self._repo(project)
        sha = str((self._request("GET", f"/repos/{repo}/pulls/{number}").get("head") or {}).get("sha") or "")
        runs = self._request("GET", f"/repos/{repo}/actions/runs?head_sha={sha}&status=failure").get(
            "workflow_runs"
        )
        for run in runs or []:
            self._send(
                "POST", f"/repos/{repo}/actions/runs/{run['id']}/rerun-failed-jobs", None
            )  # 201, no body
        return bool(runs)

    def _annotations(self, project: HostProject, run: dict[str, Any]) -> str:
        """A failed check run's failure annotations (file, line, message: what the test runner reported), as
        lines a fix pass reads; '' when it has none or GitHub will not give them."""
        if not run.get("output", {}).get("annotations_count"):
            return ""
        try:
            found = self._request("GET", f"/repos/{self._repo(project)}/check-runs/{run['id']}/annotations")
        except HostError:
            return ""
        notes = [a for a in found or [] if a.get("annotation_level") in ("failure", "warning")][:20]
        lines = [
            f"- {a.get('path')}:{a.get('start_line')}: {' '.join(str(a.get('message') or '').split())[:600]}"
            for a in notes
        ]
        return "\nFailures it reported:\n" + "\n".join(lines) if lines else ""

    def _checks(self, project: HostProject, sha: str) -> tuple[CiState, tuple[str, ...]]:
        """The head commit's check runs: failed when one failed, running while one is not complete."""
        runs = self._request("GET", f"/repos/{self._repo(project)}/commits/{sha}/check-runs").get(
            "check_runs"
        )
        if not runs:
            return "none", ()
        failed = tuple(
            f"{r['name']} — {r.get('html_url') or r.get('details_url') or ''}{self._annotations(project, r)}"
            for r in runs
            if r.get("conclusion") in _CHECK_FAILED
        )
        if failed:
            return "failed", failed
        if any(r.get("status") != "completed" for r in runs):
            return "running", ()
        return "success", ()

    def merge_request_comments(self, project: HostProject, number: int) -> list[ReviewComment]:
        repo = self._repo(project)
        reviews = self._request("GET", f"/repos/{repo}/pulls/{number}/reviews")
        comments = self._request("GET", f"/repos/{repo}/issues/{number}/comments")
        inline = self._request("GET", f"/repos/{repo}/pulls/{number}/comments?per_page=100")
        found = [(r["submitted_at"] or "", f"r{r['id']}", r["body"] or "", _login(r)) for r in reviews]
        found += [(c["created_at"], str(c["id"]), c["body"] or "", _login(c)) for c in comments]
        found += [(c["created_at"], f"c{c['id']}", _on_line(c), _login(c)) for c in inline]
        return [
            ReviewComment(cid, body, author)
            for _, cid, body, author in sorted(found)
            if body.strip() and not body.startswith(OWN_MARKS)
        ]

    def update_merge_request(self, project: HostProject, number: int, changes: MrChanges) -> None:
        repo = self._repo(project)
        fields = {"body": changes.description} if changes.description is not None else {}
        if changes.title:
            fields["title"] = changes.title
        if changes.state:
            fields["state"] = changes.state
        if fields:
            self._request("PATCH", f"/repos/{repo}/pulls/{number}", fields)
        if changes.labels:
            self._request("POST", f"/repos/{repo}/issues/{number}/labels", {"labels": list(changes.labels)})
        if changes.assignee:
            login = self._me() if changes.assignee == "me" else changes.assignee.removeprefix("@")
            self._request("POST", f"/repos/{repo}/issues/{number}/assignees", {"assignees": [login]})

    def request_review(self, project: HostProject, number: int, users: list[str]) -> list[str]:
        """Re-request their review (it works for someone who already reviewed, too)."""
        me = self._me()
        asked = [u for u in dict.fromkeys(users) if u and u != me]
        if asked:
            path = f"/repos/{self._repo(project)}/pulls/{number}/requested_reviewers"
            self._request("POST", path, {"reviewers": asked})
        return asked

    def comment_merge_request(self, project: HostProject, number: int, body: str) -> None:
        self.comment_issue(project, number, body)  # a PR's conversation is its issue's comments

    def create_issue(self, project: HostProject, title: str, body: str = "") -> IssueRef:
        data = self._request("POST", f"/repos/{self._repo(project)}/issues", {"title": title, "body": body})
        return IssueRef(number=data["number"], url=data["html_url"])

    def set_issue_status(self, project: HostProject, number: int, status: str) -> None:
        base = f"/repos/{self._repo(project)}/issues/{number}"
        new_label = f"{_LIMO_PREFIX}{status}"
        for label in self._request("GET", f"{base}/labels"):
            name = label["name"]
            if name.startswith((_LIMO_PREFIX, _OLD_PREFIX)) and name != new_label:
                self._request("DELETE", f"{base}/labels/{quote(name, safe=':')}")
        self._request("POST", f"{base}/labels", {"labels": [new_label]})

    def set_issue_body(self, project: HostProject, number: int, body: str) -> None:
        self._request("PATCH", f"/repos/{self._repo(project)}/issues/{number}", {"body": body})

    def set_issue_title(self, project: HostProject, number: int, title: str) -> None:
        self._request("PATCH", f"/repos/{self._repo(project)}/issues/{number}", {"title": title})

    def add_issue_label(self, project: HostProject, number: int, label: str) -> None:
        base = f"/repos/{self._repo(project)}/issues/{number}"
        self._request("POST", f"{base}/labels", {"labels": [label]})

    def comment_issue(self, project: HostProject, number: int, body: str) -> str:
        base = f"/repos/{self._repo(project)}/issues/{number}"
        return str(self._request("POST", f"{base}/comments", {"body": body}).get("id") or "")

    def edit_issue_comment(self, project: HostProject, number: int, comment_id: str, body: str) -> None:
        self._request("PATCH", f"/repos/{self._repo(project)}/issues/comments/{comment_id}", {"body": body})

    def linked_work(self, project: HostProject, number: int) -> list[LinkedWork]:
        repo = self._repo(project)
        owner, name = repo.split("/", 1)
        result = self._request(
            "POST",
            "/graphql",
            {"query": _LINKED, "variables": {"owner": owner, "name": name, "number": number}},
        )
        issue = (((result or {}).get("data") or {}).get("repository") or {}).get("issue") or {}
        found = [
            LinkedWork(str(pr["headRefName"]), int(pr["number"]), str(pr["url"]))
            for pr in (issue.get("closedByPullRequestsReferences") or {}).get("nodes") or []
            if pr.get("state") == "OPEN" and (pr.get("headRepository") or {}).get("nameWithOwner") == repo
        ]
        found += [
            LinkedWork(str(node["ref"]["name"]))
            for node in (issue.get("linkedBranches") or {}).get("nodes") or []
            if node.get("ref")
        ]
        return unique_work(found)

    def add_sub_issue(self, project: HostProject, parent: int, child: int) -> None:
        repo = self._repo(project)
        child_id = self._request("GET", f"/repos/{repo}/issues/{child}")["id"]  # the API wants its id
        self._request("POST", f"/repos/{repo}/issues/{parent}/sub_issues", {"sub_issue_id": child_id})

    def close_issue(self, project: HostProject, number: int) -> None:
        path = f"/repos/{self._repo(project)}/issues/{number}"
        self._request("PATCH", path, {"state": "closed", "state_reason": "completed"})

    def reopen_issue(self, project: HostProject, number: int) -> None:
        self._request("PATCH", f"/repos/{self._repo(project)}/issues/{number}", {"state": "open"})

    def clear_issue_status(self, project: HostProject, number: int) -> None:
        base = f"/repos/{self._repo(project)}/issues/{number}"
        for label in self._request("GET", f"{base}/labels"):
            if label["name"].startswith((_LIMO_PREFIX, _OLD_PREFIX)):
                self._request("DELETE", f"{base}/labels/{quote(label['name'], safe=':')}")

    def get_issue(self, project: HostProject, number: int) -> HostIssue:
        base = f"/repos/{self._repo(project)}/issues/{number}"
        data = self._request("GET", base)
        if "pull_request" in data:
            raise HostError(f"github #{number} is a pull request, not an issue")
        comments = self._request("GET", f"{base}/comments?per_page=100")
        return HostIssue(
            number=number,
            url=str(data["html_url"]),
            title=str(data["title"]),
            body=str(data.get("body") or ""),
            state="open" if data["state"] == "open" else "closed",
            labels=tuple(str(label["name"]) for label in data.get("labels") or []),
            comments=tuple(
                ReviewComment(str(c["id"]), c["body"] or "", _login(c))
                for c in comments
                if (c["body"] or "").strip() and not c["body"].startswith(OWN_MARKS)
            ),
        )

    def issue_comments(self, project: HostProject, number: int) -> list[IssueComment]:
        base = f"/repos/{self._repo(project)}/issues/{number}"
        comments = self._request("GET", f"{base}/comments")
        me = self._me()
        return [
            IssueComment(str(comment["id"]), comment["body"], comment["user"]["login"] == me)
            for comment in comments
        ]
