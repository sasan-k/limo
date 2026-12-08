import hashlib
import json
from pathlib import Path

from pydantic import BaseModel

from limo.common.errors import ExternalError
from limo.hosts.issue_repo import IssueRepo, IssueRow
from limo.hosts.ports import HostError, HostProject, RepoHost
from limo.projects.models import Project
from limo.requirements.ticket_doc import TicketMeta, ticket_body, ticket_meta
from limo.runner.tickets import TicketBoard, TicketState

FINISHED = ("done", "abandoned")


class IssueSync(BaseModel):
    """What one issue sync wrote on the repo host."""

    created: int
    updated: int


def _hash(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


class IssueService:
    def __init__(self, host: RepoHost, repo: IssueRepo, board: TicketBoard) -> None:
        self._host = host
        self._repo = repo
        self._board = board

    def _metas(self, workspace: Path, project: str) -> dict[str, TicketMeta]:
        rows = json.loads(self._board.board_json(workspace, project))
        return {r["id"]: ticket_meta(r) for r in rows}

    def sync(self, project: Project, states: list[TicketState]) -> IssueSync:
        """Each open ticket gets an issue: title, a description built from its spec files (rewritten when they
        change, e.g. once it is planned) and a status label. Returns how many issues it created and
        updated."""
        result = IssueSync(created=0, updated=0)
        rows = self._repo.for_project(project.id)
        live = [s for s in states if s.id in rows or s.status not in FINISHED]
        if not live and not rows:
            return result
        workspace = Path(project.workspace)
        metas = self._metas(workspace, project.name)
        numbers = {ticket: row.number for ticket, row in rows.items()}
        hp = HostProject(name=project.name, git_url=project.git_url, kind=project.host)
        try:
            for state in live:
                row = rows.get(state.id)
                meta = metas.get(state.id)
                if meta is None:
                    continue
                body = ticket_body(workspace, meta, numbers)
                if row is None:
                    ref = self._host.create_issue(hp, f"{state.id}: {meta.title}", body)
                    self._host.set_issue_status(hp, ref.number, state.status)
                    numbers[state.id] = ref.number
                    self._repo.add(
                        project.id,
                        IssueRow(state.id, ref.number, ref.url, state.status, _hash(body)),
                    )
                    result.created += 1
                    continue
                changed = False
                if row.body_hash != _hash(body):
                    self._host.set_issue_body(hp, row.number, body)
                    self._repo.set_body_hash(project.id, state.id, _hash(body))
                    changed = True
                if row.status != state.status:
                    self._host.set_issue_status(hp, row.number, state.status)
                    self._repo.set_status(project.id, state.id, state.status)
                    changed = True
                result.updated += int(changed)
            result.updated += self._drop_gone(project, hp, rows, {s.id for s in states})
        except HostError as e:
            raise ExternalError("host_error", "repo host call failed") from e
        return result

    def _drop_gone(self, project: Project, hp: HostProject, rows: dict[str, IssueRow], ids: set[str]) -> int:
        """Issues of tickets no map lists any more (Revise tickets dropped them) are marked abandoned."""
        gone = [(t, row) for t, row in rows.items() if t not in ids and row.status not in FINISHED]
        for ticket, row in gone:
            self._host.set_issue_status(hp, row.number, "abandoned")
            self._repo.set_status(project.id, ticket, "abandoned")
        return len(gone)
