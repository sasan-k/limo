from typing import Any, Literal
from urllib.parse import quote

from limo.hosts.ci_log import failed_cases, job_report
from limo.hosts.http import HttpHost
from limo.hosts.ports import (
    OWN_MARKS,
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
    unique_work,
)
from limo.hosts.repo_url import repo_host

_LIMO_PREFIX = "agent:"  # issue status label
_OLD_PREFIX = "limo:"  # the label prefix before 2026-12-06, removed on the next status change
_DEVELOPER = 30  # GitLab access level that may push branches and open merge requests
NOTES = "notes?sort=asc&per_page=100"  # GitLab's default page is 20 notes: later ones would be missed
PAGES = 50  # at most 5000 notes read
_CI_DONE = {
    "success": "success",
    "skipped": "success",
    "manual": "success",
    "failed": "failed",
    "canceled": "failed",
}


def _on_line(note: dict[str, Any]) -> str:
    """A diff note, with where it points: `path:line` before its text (other notes as they are)."""
    body = str(note["body"])
    position = note.get("position") or {}
    path = position.get("new_path") or position.get("old_path")
    line = position.get("new_line") or position.get("old_line")
    if not path or body.startswith(OWN_MARKS):
        return body
    return f"`{path}:{line}` {body}" if line else f"`{path}` {body}"


class GitLabHost(HttpHost):
    label = "gitlab"
    user_field = "username"
    login_hint = "; set GITLAB_TOKEN or run glab auth login --hostname {server}"

    def _auth_headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}  # a personal token or a glab (OAuth) login

    def _api(self, project: HostProject) -> str:
        """The configured API URL (LIMO_GITLAB_API_URL), else the API of the server in the repo's git URL:
        a self-hosted GitLab needs no setting."""
        return "" if self._client.base_url.host else f"https://{repo_host(project.git_url)}/api/v4"

    def _notes(self, path: str) -> list[dict[str, Any]]:
        """Every note at `path` (oldest first), page by page: a long MR has more than one page, and its
        newest comments are on the last."""
        found: list[dict[str, Any]] = []
        for page in range(1, PAGES + 1):
            batch = self._request("GET", f"{path}&page={page}") or []
            found += batch
            if len(batch) < 100:  # noqa: PLR2004 - the page size in NOTES
                break
        return found

    def _project(self, project: HostProject) -> str:
        return f"{self._api(project)}/projects/{quote(self._repo(project), safe='')}"

    def open_merge_request(self, project: HostProject, branch: str, base: str, title: str) -> MergeRequestRef:
        data = self._request(
            "POST",
            f"{self._project(project)}/merge_requests",
            {"source_branch": branch, "target_branch": base, "title": title},
        )
        return MergeRequestRef(number=data["iid"], url=data["web_url"])

    def repo_access(self, project: HostProject) -> RepoPermissions:
        data = self._request("GET", f"{self._project(project)}")
        access = data.get("permissions") or {}
        levels = [(access.get(k) or {}).get("access_level", 0) for k in ("project_access", "group_access")]
        return RepoPermissions(can_push=max(levels) >= _DEVELOPER)

    def find_merge_request(self, project: HostProject, branch: str) -> MergeRequestRef | None:
        path = f"{self._project(project)}/merge_requests"
        mrs = self._request("GET", f"{path}?source_branch={quote(branch, safe='')}")
        return MergeRequestRef(number=mrs[0]["iid"], url=mrs[0]["web_url"]) if mrs else None

    def enable_auto_merge(self, project: HostProject, number: int) -> str:
        mr = self._request(
            "PUT",
            f"{self._project(project)}/merge_requests/{number}/merge",
            {"merge_when_pipeline_succeeds": True, "auto_merge": True},  # auto_merge: GitLab 17.11+
        )
        # an MR whose pipeline already passed (or that has none) is merged at once
        return "merged" if isinstance(mr, dict) and mr.get("state") == "merged" else "on"

    def merge_request_status(self, project: HostProject, number: int) -> MrStatus:
        base = f"{self._project(project)}/merge_requests/{number}"
        mr = self._request("GET", base)
        approvals = self._request("GET", f"{base}/approvals")
        notes = self._notes(f"{base}/{NOTES}")  # the user's own comments too: Limo may act as them
        state: Literal["open", "merged", "closed"]
        if mr["state"] == "merged":
            state = "merged"
        elif mr["state"] == "opened":
            state = "open"
        else:
            state = "closed"
        changes = [
            ReviewComment(str(note["id"]), _on_line(note), note["author"]["username"])
            for note in notes
            if not note["system"] and not note["body"].startswith(OWN_MARKS)
        ]
        pipeline = mr.get("head_pipeline") or {}
        sha = str(mr.get("sha") or "")
        ci = _CI_DONE.get(pipeline.get("status", ""), "running") if pipeline else "none"
        if pipeline and pipeline.get("sha") and pipeline["sha"] != sha:
            ci = "running"  # the head's own pipeline is not there yet: the last one ran an older commit
        failed: tuple[str, ...] = ()
        if ci == "failed":
            jobs = self._request(
                "GET", f"{self._project(project)}/pipelines/{pipeline['id']}/jobs?scope[]=failed"
            )
            report = self._test_report(project, pipeline["id"])
            failed = tuple(self._failed_job(project, j, report) for j in jobs) or (
                str(pipeline.get("web_url", "")),
            )
        return MrStatus(
            state=state,
            approved=bool(approvals["approved"]),
            change_requests=changes,
            head_sha=sha,
            ci=ci,  # type: ignore[arg-type]
            ci_failed=failed,
            auto_merge=bool(mr.get("merge_when_pipeline_succeeds") or mr.get("auto_merge_enabled")),
        )

    def retry_pipeline(self, project: HostProject, number: int) -> bool:
        mr = self._request("GET", f"{self._project(project)}/merge_requests/{number}")
        pipeline = mr.get("head_pipeline") or {}
        if pipeline.get("status") != "failed":
            return False
        self._request("POST", f"{self._project(project)}/pipelines/{pipeline['id']}/retry")
        return True

    def _test_report(self, project: HostProject, pipeline: int) -> dict[str, Any]:
        """The pipeline's test report (its jobs' JUnit XML, parsed by GitLab); empty when it has none."""
        try:
            report = self._request("GET", f"{self._project(project)}/pipelines/{pipeline}/test_report")
        except HostError:
            return {}
        return report if isinstance(report, dict) else {}

    def _failed_job(self, project: HostProject, job: dict[str, Any], report: dict[str, Any]) -> str:
        """A failed job as "name — url", its failed tests from the test report, then every failure block of
        its log and its last lines: what a fix pass needs and cannot fetch itself (the agent has no GitLab
        login). Several failures are all kept. The log is left out if GitLab will not give it."""
        head = f"{job['name']} — {job['web_url']}"
        cases = failed_cases(report, str(job["name"]))
        try:
            log = self._text(f"{self._project(project)}/jobs/{job['id']}/trace")
        except HostError as e:
            return f"{head}\n{cases}(log not read: {e})"
        return f"{head}\n{cases}{job_report(log)}"

    def merge_request_comments(self, project: HostProject, number: int) -> list[ReviewComment]:
        notes = self._notes(f"{self._project(project)}/merge_requests/{number}/{NOTES}")
        return [
            ReviewComment(str(note["id"]), _on_line(note), note["author"]["username"])
            for note in notes
            if not note["system"] and not note["body"].startswith(OWN_MARKS)
        ]

    def update_merge_request(self, project: HostProject, number: int, changes: MrChanges) -> None:
        body: dict[str, Any] = {}
        if changes.description is not None:
            body["description"] = changes.description
        if changes.title:
            body["title"] = changes.title
        if changes.labels:
            body["add_labels"] = ",".join(changes.labels)
        if changes.state:
            body["state_event"] = "close" if changes.state == "closed" else "reopen"
        if changes.assignee:
            body["assignee_id"] = self._user_id(project, changes.assignee)
        if body:
            self._request("PUT", f"{self._project(project)}/merge_requests/{number}", body)

    def _user_id(self, project: HostProject, login: str) -> int:
        name = self._me(self._api(project)) if login == "me" else login.removeprefix("@")
        found = self._request("GET", f"{self._api(project)}/users?username={quote(name, safe='')}")
        if not found:
            raise HostError(f"gitlab user {name} not found")
        return int(found[0]["id"])

    def request_review(self, project: HostProject, number: int, users: list[str]) -> list[str]:
        """Add them to the MR's reviewers (kept: the ones already there); the @mention in Limo's reply is
        what notifies them again."""
        me = self._me(self._api(project))
        asked = [u for u in dict.fromkeys(users) if u and u != me]
        if not asked:
            return []
        path = f"{self._project(project)}/merge_requests/{number}"
        current = [r["id"] for r in self._request("GET", path).get("reviewers") or []]
        found = [
            self._request("GET", f"{self._api(project)}/users?username={quote(u, safe='')}") for u in asked
        ]
        ids = [match[0]["id"] for match in found if match and match[0]["id"] not in current]
        if ids:  # a comma-separated list: GitLab reads it as the id array (and glab sends plain fields)
            self._request("PUT", path, {"reviewer_ids": ",".join(str(i) for i in current + ids)})
        return asked

    def comment_merge_request(self, project: HostProject, number: int, body: str) -> None:
        self._request("POST", f"{self._project(project)}/merge_requests/{number}/notes", {"body": body})

    def create_issue(self, project: HostProject, title: str, body: str = "") -> IssueRef:
        fields = {"title": title, "description": body}
        data = self._request("POST", f"{self._project(project)}/issues", fields)
        return IssueRef(number=data["iid"], url=data["web_url"])

    def set_issue_body(self, project: HostProject, number: int, body: str) -> None:
        self._request("PUT", f"{self._project(project)}/issues/{number}", {"description": body})

    def set_issue_status(self, project: HostProject, number: int, status: str) -> None:
        path = f"{self._project(project)}/issues/{number}"
        new_label = f"{_LIMO_PREFIX}{status}"
        issue = self._request("GET", path)
        ours = (_LIMO_PREFIX, _OLD_PREFIX)
        others = [label for label in issue["labels"] if label.startswith(ours) and label != new_label]
        self._request("PUT", path, {"add_labels": new_label, "remove_labels": ",".join(others)})

    def set_issue_title(self, project: HostProject, number: int, title: str) -> None:
        self._request("PUT", f"{self._project(project)}/issues/{number}", {"title": title})

    def add_issue_label(self, project: HostProject, number: int, label: str) -> None:
        self._request("PUT", f"{self._project(project)}/issues/{number}", {"add_labels": label})

    def comment_issue(self, project: HostProject, number: int, body: str) -> str:
        note = self._request("POST", f"{self._project(project)}/issues/{number}/notes", {"body": body})
        return str(note.get("id") or "")

    def edit_issue_comment(self, project: HostProject, number: int, comment_id: str, body: str) -> None:
        path = f"{self._project(project)}/issues/{number}/notes/{comment_id}"
        self._request("PUT", path, {"body": body})

    def linked_work(self, project: HostProject, number: int) -> list[LinkedWork]:
        base = self._project(project)
        mrs = self._request("GET", f"{base}/issues/{number}/related_merge_requests") or []
        found = [
            LinkedWork(str(mr["source_branch"]), int(mr["iid"]), str(mr["web_url"]))
            for mr in mrs
            if mr.get("state") == "opened" and mr.get("source_project_id") == mr.get("target_project_id")
        ]
        branches = self._request("GET", f"{base}/repository/branches?search=%5E{number}-") or []
        found += [LinkedWork(str(b["name"])) for b in branches]
        return unique_work(found)

    def add_sub_issue(self, project: HostProject, parent: int, child: int) -> None:
        project_id = self._request("GET", self._project(project))["id"]
        path = f"{self._project(project)}/issues/{parent}/links"
        self._request("POST", path, {"target_project_id": project_id, "target_issue_iid": child})

    def close_issue(self, project: HostProject, number: int) -> None:
        self._request("PUT", f"{self._project(project)}/issues/{number}", {"state_event": "close"})

    def reopen_issue(self, project: HostProject, number: int) -> None:
        self._request("PUT", f"{self._project(project)}/issues/{number}", {"state_event": "reopen"})

    def clear_issue_status(self, project: HostProject, number: int) -> None:
        path = f"{self._project(project)}/issues/{number}"
        ours = [
            label
            for label in self._request("GET", path)["labels"]
            if label.startswith((_LIMO_PREFIX, _OLD_PREFIX))
        ]
        if ours:
            self._request("PUT", path, {"remove_labels": ",".join(ours)})

    def get_issue(self, project: HostProject, number: int) -> HostIssue:
        base = f"{self._project(project)}/issues/{number}"
        data = self._request("GET", base)
        notes = self._notes(f"{base}/{NOTES}")
        return HostIssue(
            number=number,
            url=str(data["web_url"]),
            title=str(data["title"]),
            body=str(data.get("description") or ""),
            state="open" if data["state"] == "opened" else "closed",
            labels=tuple(str(label) for label in data.get("labels") or []),
            comments=tuple(
                ReviewComment(
                    str(n["id"]), n["body"] or "", str((n.get("author") or {}).get("username") or "")
                )
                for n in notes
                if not n["system"] and (n["body"] or "").strip() and not n["body"].startswith(OWN_MARKS)
            ),
        )

    def issue_comments(self, project: HostProject, number: int) -> list[IssueComment]:
        notes = self._notes(f"{self._project(project)}/issues/{number}/{NOTES}")
        me = self._me(self._api(project))
        return [
            IssueComment(str(note["id"]), note["body"], note["author"]["username"] == me)
            for note in notes
            if not note["system"]
        ]
