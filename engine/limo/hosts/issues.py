import hashlib
import json
from pathlib import Path

from pydantic import BaseModel

from limo.common.errors import ExternalError
from limo.hosts.issue_repo import IssueRepo, IssueRow
from limo.hosts.ports import LIMO_MARK, HostError, HostProject, RepoHost
from limo.projects.models import Project
from limo.requirements.importing import IssueSource, requirement_source
from limo.requirements.ticket_doc import TicketMeta, ticket_body, ticket_meta
from limo.runner.tickets import TicketBoard, TicketState

FINISHED = ("done", "abandoned")


class IssueSync(BaseModel):
    """What one issue sync wrote on the repo host."""

    created: int
    updated: int


def _hash(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()


def _adopted_comment(ticket: str, meta: TicketMeta, body: str) -> str:
    """The one comment an adopted issue carries: which ticket works on it, and the ticket's description."""
    head = f"The agent works on this issue as **{ticket}: {meta.title}**. This comment follows its progress."
    return f"{LIMO_MARK}\n{head}\n\n{body}"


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
                source = self._adoptable(workspace, meta, metas, numbers) if row is None else None
                if source is not None:
                    comment = self._host.comment_issue(
                        hp, source.number, _adopted_comment(state.id, meta, body)
                    )
                    self._host.set_issue_status(hp, source.number, state.status)
                    numbers[state.id] = source.number
                    self._repo.add(
                        project.id,
                        IssueRow(state.id, source.number, source.url, state.status, _hash(body), comment),
                    )
                    result.updated += 1
                    continue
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
                    if row.comment_id:  # an adopted issue: the human's description stays as it is
                        text = _adopted_comment(state.id, meta, body)
                        self._host.edit_issue_comment(hp, row.number, row.comment_id, text)
                    else:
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

    def _adoptable(
        self, workspace: Path, meta: TicketMeta, metas: dict[str, TicketMeta], numbers: dict[str, int]
    ) -> IssueSource | None:
        """The issue this ticket takes over instead of opening its own: its requirement was imported from
        it, the ticket is that requirement's only one, and no ticket has the issue yet."""
        if not meta.requirement:
            return None
        source = requirement_source(workspace, meta.requirement)
        if source is None or source.number in numbers.values():
            return None
        siblings = [m.id for m in metas.values() if m.requirement == meta.requirement]
        return source if siblings == [meta.id] else None

    def _drop_gone(self, project: Project, hp: HostProject, rows: dict[str, IssueRow], ids: set[str]) -> int:
        """Issues of tickets no map lists any more (Revise tickets dropped them) are marked abandoned."""
        gone = [(t, row) for t, row in rows.items() if t not in ids and row.status not in FINISHED]
        for ticket, row in gone:
            self._host.set_issue_status(hp, row.number, "abandoned")
            self._repo.set_status(project.id, ticket, "abandoned")
        return len(gone)
