"""Cancel a requirement: while nothing of it is built, it goes with all its tickets. Their issues are closed
with a note, their plans, reports and pending ADRs are removed, and the document's folder and review branch
go. A `cancelled.md` stays in the folder so its ids are never used again."""

import json
import logging
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from limo.agents.service import RunService
from limo.common.errors import ExternalError
from limo.hosts.issue_repo import IssueRepo
from limo.hosts.ports import LIMO_MARK, HostError, HostProject, RepoHost
from limo.hosts.repo import MergeRequestRepo
from limo.projects.models import Project
from limo.requirements.paths import WORK, plan_rel, reports_dir, rq_dir
from limo.runner.repo import QueueRepo, StartedRepo
from limo.runner.tickets import TicketBoard, TicketRef
from limo.vcs.git import GitError, GitOps

log = logging.getLogger(__name__)

CANCELLED_FILE = "cancelled.md"
ACTIVE = ("queued", "running")
IDS = re.compile(r"\b(?:REQ|SC|TKT|Q|NFR)-\d+\b")


@dataclass(frozen=True)
class CancelStores:
    issues: IssueRepo
    mrs: MergeRequestRepo
    queue: QueueRepo
    started: StartedRepo


class RequirementCancel:
    def __init__(
        self, host: RepoHost, board: TicketBoard, runs: RunService, git: GitOps, stores: CancelStores
    ) -> None:
        self._host = host
        self._board = board
        self._runs = runs
        self._git = git
        self._stores = stores

    def tickets(self, project: Project, requirement: str) -> list[dict[str, Any]]:
        rows = json.loads(self._board.board_json(Path(project.workspace), project.name))
        return [t for t in rows if t.get("requirement") == requirement]

    def blocker(self, project: Project, requirement: str, status: str) -> str | None:
        """Why the requirement cannot be cancelled, or None: nothing of it built, no run of it under way,
        no other ticket depending on its tickets, and its document not merged into the default branch."""
        if status == "specifying":
            return f"spec is running on {requirement}; cancel once it finishes"
        every = json.loads(self._board.board_json(Path(project.workspace), project.name))
        mine = [t for t in every if t.get("requirement") == requirement]
        reason = self._started_ticket(project, mine) or _needed(
            every, requirement, {str(t["id"]) for t in mine}
        )
        if reason is None and self._merged(project, requirement):
            reason = f"{requirement}'s files are already merged into {project.default_branch}"
        return reason

    def _started_ticket(self, project: Project, mine: list[dict[str, Any]]) -> str | None:
        mrs = self._stores.mrs.latest_by_ticket(project.id)
        busy = self._busy(project, {str(t["id"]) for t in mine})
        for t in mine:
            if int(t.get("build_tries") or 0) > 0 or t["id"] in mrs:
                return f"{t['id']} is already built; only work not built yet can be cancelled"
            if t["id"] in busy:
                return f"{t['id']} has a run under way; cancel once it finishes"
        return None

    def _busy(self, project: Project, ids: set[str]) -> set[str]:
        """Its tickets with a queued or running run, a batch plan's included (`tickets=` in its args)."""
        busy = self._runs.active_tickets(project.id) & ids
        for run in self._runs.runs_for_agent(project.id, "plan", 20):
            if run.status in ACTIVE:
                busy |= {t for t in ids if re.search(rf"\b{t}\b", run.args or "")}
        return busy

    def _merged(self, project: Project, requirement: str) -> bool:
        workspace = Path(project.workspace)
        folder = f"{WORK}/requirements/{requirement}"
        try:
            ref = f"origin/{project.default_branch}"
            return bool(self._git.tree_files(workspace, ref, folder)) or self._git.has_tracked(
                workspace, folder
            )
        except GitError as e:
            log.warning("%s: merge state not read: %s", requirement, e)
            return False

    def cancel(self, project: Project, requirement: str) -> None:
        """Close its tickets' issues, forget the tickets, remove their files and the document's; the caller
        checked `blocker` and drops the document's record and branch."""
        tickets = self.tickets(project, requirement)
        ids = [str(t["id"]) for t in tickets]
        self._close_issues(project, requirement, ids)
        workspace = Path(project.workspace)
        for ticket in ids:
            ref = TicketRef(workspace, project.name, ticket)
            self._board.set_status(ref, "abandoned", f"{requirement} was cancelled")
        self._stores.queue.remove(project.id, set(ids))
        self._stores.started.remove(project.id, set(ids))
        _remove_ticket_files(workspace, ids)
        folder = rq_dir(workspace, requirement)
        used = sorted(set(IDS.findall(_text(folder))) | set(ids), key=_id_order)
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        at = datetime.now(UTC).isoformat(timespec="seconds")
        note = f"# {requirement} — cancelled {at}\n\nIts ids are never used again: {' '.join(used)}\n"
        (folder / CANCELLED_FILE).write_text(note)

    def _close_issues(self, project: Project, requirement: str, ids: list[str]) -> None:
        """Each ticket's own issue is labelled abandoned and closed with a note; an imported issue a ticket
        took over is the person's: its status comment says so and its label goes, but it stays open."""
        rows = self._stores.issues.for_project(project.id)
        hp = HostProject(name=project.name, git_url=project.git_url, kind=project.host)
        why = f"Cancelled: requirement {requirement} was cancelled in Limo, so this ticket is not needed."
        for ticket in ids:
            row = rows.get(ticket)
            if row is None:
                continue
            try:
                if row.comment_id:
                    self._host.edit_issue_comment(hp, row.number, row.comment_id, f"{LIMO_MARK}\n{why}")
                    self._host.clear_issue_status(hp, row.number)
                else:
                    self._host.set_issue_status(hp, row.number, "abandoned")
                    self._host.comment_issue(hp, row.number, f"{LIMO_MARK}\n{ticket}: {why}")
                    self._host.close_issue(hp, row.number)
            except HostError as e:
                raise ExternalError("host_error", f"issue #{row.number} of {ticket} not closed: {e}") from e
            self._stores.issues.delete(project.id, ticket)


def _needed(every: list[dict[str, Any]], requirement: str, ids: set[str]) -> str | None:
    """Another requirement's open ticket that depends on one of these."""
    for t in every:
        needed = ids & set(t.get("depends_on") or [])
        if t.get("requirement") != requirement and needed and t.get("status") not in ("done", "abandoned"):
            return f"{t['id']} depends on {', '.join(sorted(needed))}"
    return None


def _remove_ticket_files(workspace: Path, ids: list[str]) -> None:
    """Plans, stage and review reports, and ADR records still pending in work/adr/ of the tickets."""
    for ticket in ids:
        (workspace / plan_rel(ticket)).unlink(missing_ok=True)
        for report in reports_dir(workspace).glob(f"{ticket}-*.md"):
            report.unlink()
    adr = workspace / WORK / "adr"
    if adr.is_dir():
        for record in adr.rglob("ADR-*.md"):
            source = re.search(r"^source: (TKT-\d+)\s*$", record.read_text(errors="ignore"), re.M)
            if source and source.group(1) in ids:
                record.unlink()


def _text(folder: Path) -> str:
    return "\n".join(f.read_text(errors="ignore") for f in folder.rglob("*") if f.is_file())


def _id_order(ident: str) -> tuple[str, int]:
    kind, number = ident.rsplit("-", 1)
    return kind, int(number)
