"""Archive a requirement: it and its tickets leave the board, the runner, MR checks and the inbox, and nothing
is deleted (files, ticket states, runs, tokens, branches, worktrees stay). Optionally its tickets' open issues
and MRs are closed with a comment; Restore brings it all back and reopens what archiving closed."""

import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from limo.agents.service import RunService
from limo.hosts.issue_repo import IssueRepo
from limo.hosts.ports import LIMO_MARK, HostError, HostProject, MrChanges, RepoHost
from limo.hosts.repo import MergeRequestRepo
from limo.incidents.repo import IncidentRepo
from limo.projects.models import Project
from limo.projects.ticket_repos import ProjectRepos
from limo.requirements.models import ArchiveResult
from limo.runner.repo import QueueRepo, StartedRepo
from limo.runner.tickets import TicketBoard

log = logging.getLogger(__name__)

FINISHED = ("done", "abandoned")
ACTIVE = ("queued", "running")


@dataclass(frozen=True)
class ArchiveStores:
    issues: IssueRepo
    mrs: MergeRequestRepo
    queue: QueueRepo
    started: StartedRepo
    incidents: IncidentRepo


class RequirementArchive:
    def __init__(
        self, host: RepoHost, board: TicketBoard, runs: RunService, repos: ProjectRepos, stores: ArchiveStores
    ) -> None:
        self._host = host
        self._board = board
        self._runs = runs
        self._repos = repos
        self._stores = stores

    def tickets(self, project: Project, requirement: str) -> list[dict[str, Any]]:
        """Its tickets, archived or not."""
        rows = json.loads(self._board.board_json(Path(project.workspace), project.name, "all"))
        return [t for t in rows if t.get("requirement") == requirement]

    def blocker(self, project: Project, requirement: str, status: str) -> str | None:
        """Why it cannot be archived now, or None: no run of it under way, and no open ticket of another
        requirement depending on one of its tickets not done yet."""
        if status == "specifying":
            return f"spec is running on {requirement}; archive once it finishes"
        for run in self._runs.runs_for_requirement(project.id, requirement):
            if run.status in ACTIVE:
                return f"a {run.agent} run of {requirement} is under way; archive once it finishes"
        every = json.loads(self._board.board_json(Path(project.workspace), project.name))
        own = self.tickets(project, requirement)
        mine = {str(t["id"]) for t in own}
        unmet = {str(t["id"]) for t in own if t.get("status") != "done"}  # a done one stays a met dependency
        busy = self._busy(project, mine)
        if busy:
            return f"{busy} has a run under way; archive once it finishes"
        for t in every:
            needed = unmet & set(t.get("depends_on") or [])
            if t.get("requirement") != requirement and needed and t.get("status") not in FINISHED:
                return f"{t['id']} depends on {', '.join(sorted(needed))}"
        return None

    def _busy(self, project: Project, ids: set[str]) -> str | None:
        """One of its tickets with a queued or running run, a batch plan's included (named in its note)."""
        busy = self._runs.active_tickets(project.id) & ids
        for run in self._runs.runs_for_agent(project.id, "plan", 20):
            if run.status in ACTIVE:
                text = f"{run.args or ''} {run.note or ''}"
                busy |= {t for t in ids if re.search(rf"\b{t}\b", text)}
        return min(busy) if busy else None

    def take_off(self, project: Project, requirement: str) -> set[str]:
        """Take its tickets off the queue and close their open incidents; returns its ticket ids. Quick: no
        host call."""
        ids = {str(t["id"]) for t in self.tickets(project, requirement)}
        self._stores.queue.remove(project.id, ids)
        self._stores.started.remove(project.id, ids)
        why = json.dumps({"type": "human", "why": f"{requirement} was archived"})
        for row in self._stores.incidents.list(project.id):
            if row.ticket in ids and row.status in ("open", "needs_human"):
                self._stores.incidents.close(row.id, "resolved", why)
        return ids

    def close_on_host(self, project: Project, requirement: str, ids: set[str]) -> tuple[ArchiveResult, str]:
        """Comment on and close its tickets' open issues and MRs (two host calls each). Returns what was done
        and the record of what was closed (JSON)."""
        result = ArchiveResult()
        text = (
            f"{LIMO_MARK}\nClosed: requirement {requirement} was archived in Limo. Restoring it reopens this."
        )
        self._close_issues(project, ids, text, result)
        self._close_mrs(project, ids, text, result)
        return result, json.dumps({"issues": result.issues, "mrs": result.mrs})

    def _close_issues(self, project: Project, ids: set[str], text: str, result: ArchiveResult) -> None:
        hp = HostProject(name=project.name, git_url=project.git_url, kind=project.host)
        for ticket, row in sorted(self._stores.issues.for_project(project.id).items()):
            if ticket not in ids or row.status in FINISHED:
                continue
            try:
                self._host.comment_issue(hp, row.number, text)
                self._host.close_issue(hp, row.number)
                result.issues.append(row.number)
            except HostError as e:
                result.errors.append(f"issue #{row.number} ({ticket}) not closed: {e}")

    def _close_mrs(self, project: Project, ids: set[str], text: str, result: ArchiveResult) -> None:
        for mr in self._stores.mrs.open_for(project.id):
            if mr.ticket not in ids:
                continue
            hp = self._mr_project(project, mr.ticket)
            try:
                self._host.comment_merge_request(hp, mr.number, text)
                self._host.update_merge_request(hp, mr.number, MrChanges(state="closed"))
                result.mrs.append(mr.number)
            except HostError as e:
                result.errors.append(f"MR !{mr.number} ({mr.ticket}) not closed: {e}")

    def restore(self, project: Project, requirement: str, record: str | None) -> ArchiveResult:
        """Reopen, with a comment, the issues and MRs archiving closed."""
        result = ArchiveResult()
        closed = json.loads(record) if record else {}
        if not closed.get("issues") and not closed.get("mrs"):
            return result
        at = datetime.now(UTC).isoformat(timespec="seconds")
        text = f"{LIMO_MARK}\nReopened: requirement {requirement} was restored in Limo ({at})."
        hp = HostProject(name=project.name, git_url=project.git_url, kind=project.host)
        for number in closed.get("issues", []):
            try:
                self._host.reopen_issue(hp, number)
                self._host.comment_issue(hp, number, text)
                result.issues.append(number)
            except HostError as e:
                result.errors.append(f"issue #{number} not reopened: {e}")
        mrs = {mr.number: mr.ticket for mr in self._stores.mrs.latest_by_ticket(project.id).values()}
        for number in closed.get("mrs", []):
            mr_hp = self._mr_project(project, mrs[number]) if number in mrs else hp
            try:
                self._host.update_merge_request(mr_hp, number, MrChanges(state="open"))
                self._host.comment_merge_request(mr_hp, number, text)
                result.mrs.append(number)
            except HostError as e:
                result.errors.append(f"MR !{number} not reopened: {e}")
        return result

    def _mr_project(self, project: Project, ticket: str) -> HostProject:
        repo = self._repos.for_ticket(project, ticket)
        return HostProject(project.name, repo.git_url, repo.host)
