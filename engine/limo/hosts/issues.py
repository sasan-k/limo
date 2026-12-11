import hashlib
import json
from datetime import UTC, datetime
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
        self._hidden: set[str] = set()  # archived requirements' tickets: their issues are left alone

    def _rows(self, project: Project) -> dict[str, IssueRow]:
        """The project's issue records but an archived requirement's tickets'."""
        rows = self._repo.for_project(project.id)
        return {t: r for t, r in rows.items() if t not in self._hidden}

    def _metas(self, workspace: Path, project: str) -> dict[str, TicketMeta]:
        rows = json.loads(self._board.board_json(workspace, project))
        return {r["id"]: ticket_meta(r) for r in rows}

    def sync(
        self, project: Project, states: list[TicketState], planning: frozenset[str] = frozenset()
    ) -> IssueSync:
        """Nothing goes on the repo host for a ticket before its planning starts (`planning`, or past todo):
        then it takes over its imported issue, or a dropped ticket's issue, or opens its own (title, a
        description built from its spec files, rewritten when they change, and a status label). Dropped
        tickets' issues no ticket took over are closed once no ticket is left waiting to plan.
        Returns how many issues it created and updated."""
        result = IssueSync(created=0, updated=0)
        self._hidden = self._board.archived(Path(project.workspace), project.name)
        rows = self._rows(project)
        ids = {s.id for s in states}
        spare = sorted(
            (r for t, r in rows.items() if t not in ids and not r.comment_id and r.status not in FINISHED),
            key=lambda r: r.number,
        )
        ready = {s.id for s in states if s.status != "todo" or s.id in planning}
        live = [s for s in states if s.id in rows or s.status not in FINISHED]
        if not live and not rows:
            return result
        workspace = Path(project.workspace)
        metas = self._metas(workspace, project.name)
        hp = HostProject(name=project.name, git_url=project.git_url, kind=project.host)
        try:
            result.updated += self._reshape(project, hp, metas, ready)
            rows = self._rows(project)
            numbers = {ticket: row.number for ticket, row in rows.items()}
            for state in live:
                row = rows.get(state.id)
                meta = metas.get(state.id)
                if meta is None:
                    continue
                if row is None and state.id not in ready:
                    continue  # planning has not started: nothing on the host yet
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
                    made = self._open(project, hp, (state, meta, body), spare)
                    numbers[state.id] = made.number
                    result.created += int(made.ticket == "")
                    result.updated += int(made.ticket != "")
                    continue
                result.updated += self._refresh(project, hp, row, (state, meta, body))
            now = self._rows(project)
            waiting = any(s.id not in now and s.status not in FINISHED for s in states)
            if not waiting:  # a ticket still waiting to plan may take a dropped ticket's issue over
                result.updated += self._drop_gone(project, hp, now, ids)
            result.updated += self._link_parents(project, hp, metas)
            result.updated += self._close_parents(project, hp, metas, states)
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

    def _sources(self, workspace: Path, metas: dict[str, TicketMeta]) -> dict[str, IssueSource]:
        """Each requirement that has tickets and was imported from an issue, with that issue."""
        found = {
            m.requirement: requirement_source(workspace, m.requirement)
            for m in metas.values()
            if m.requirement
        }
        return {rq: source for rq, source in found.items() if source is not None}

    def _parents(
        self, project: Project, metas: dict[str, TicketMeta]
    ) -> tuple[dict[str, IssueRow], dict[str, IssueSource]]:
        """The ticket issues, and the imported issues that are parents: no ticket adopted them."""
        rows = self._rows(project)
        adopted = {row.number for row in rows.values() if row.comment_id}
        sources = self._sources(Path(project.workspace), metas)
        return rows, {rq: s for rq, s in sources.items() if s.number not in adopted}

    def _link_parents(self, project: Project, hp: HostProject, metas: dict[str, TicketMeta]) -> int:
        """Several tickets came from one imported issue: each ticket's issue goes under it (a sub-issue)."""
        rows, parents = self._parents(project, metas)
        linked = 0
        for ticket, row in rows.items():
            meta = metas.get(ticket)
            source = parents.get(meta.requirement) if meta else None
            if source is None or row.parent or row.number == source.number:
                continue
            self._host.add_sub_issue(hp, source.number, row.number)
            self._repo.set_parent(project.id, ticket, source.number)
            linked += 1
        return linked

    def _close_parents(
        self, project: Project, hp: HostProject, metas: dict[str, TicketMeta], states: list[TicketState]
    ) -> int:
        """An imported issue whose tickets are all finished, at least one done, is closed with a list of
        them (once). An adopted issue is closed by its ticket's MR instead."""
        rows, parents = self._parents(project, metas)
        closed = self._repo.closed_sources(project.id)
        status = {s.id: s.status for s in states}
        count = 0
        for requirement, source in parents.items():
            mine = [m for m in metas.values() if m.requirement == requirement]
            finished = all(status.get(m.id) in FINISHED for m in mine)
            if source.number in closed or not finished or not any(status.get(m.id) == "done" for m in mine):
                continue
            lines = [f"{LIMO_MARK}\nEvery ticket of this issue is finished:", ""]
            for m in mine:
                row = rows.get(m.id)
                ref = f"#{row.number} " if row else ""
                lines.append(f"- {ref}{m.id}: {m.title} — {status.get(m.id)}")
            self._host.comment_issue(hp, source.number, "\n".join(lines))
            self._host.close_issue(hp, source.number)
            self._repo.mark_closed(project.id, source.number, datetime.now(UTC).isoformat())
            count += 1
        return count

    def _reshape(
        self, project: Project, hp: HostProject, metas: dict[str, TicketMeta], ready: set[str]
    ) -> int:
        """Revise tickets changed how many tickets an imported issue has: a ticket that adopted it and now has
        siblings gets its own issue (the imported one becomes their parent); one that was dropped lets it go;
        the only ticket left under a parent closes its own issue and adopts the parent."""
        rows = self._rows(project)
        sources = self._sources(Path(project.workspace), metas)
        count = 0
        for ticket, row in rows.items():
            meta = metas.get(ticket)
            if row.comment_id and meta is None:
                self._release(hp, row, f"{ticket} was dropped when its tickets were revised.")
                self._repo.delete(project.id, ticket)
                count += 1
            elif row.comment_id and meta is not None and self._siblings(meta, metas) > 1:
                if ticket in ready:
                    self._split(project, hp, row, meta)
                else:  # not planning yet: its own issue opens once it is
                    self._release(
                        hp, row, "its tickets were revised into several, each with its own issue under this."
                    )
                    self._repo.delete(project.id, ticket)
                count += 1
            elif (
                not row.comment_id
                and meta is not None
                and (source := sources.get(meta.requirement)) is not None
                and row.parent == source.number
                and self._siblings(meta, metas) == 1
                and not any(r.comment_id and r.number == source.number for r in rows.values())
            ):
                self._merge(project, hp, row, meta, source)
                count += 1
        return count

    @staticmethod
    def _siblings(meta: TicketMeta, metas: dict[str, TicketMeta]) -> int:
        return sum(1 for m in metas.values() if m.requirement == meta.requirement)

    def _release(self, hp: HostProject, row: IssueRow, why: str) -> None:
        """The adopted issue is no longer a ticket's: its comment says why and its status label goes."""
        text = f"{LIMO_MARK}\nThe agent no longer works on this issue as one ticket: {why}"
        self._host.edit_issue_comment(hp, row.number, row.comment_id, text)
        self._host.clear_issue_status(hp, row.number)

    def _split(self, project: Project, hp: HostProject, row: IssueRow, meta: TicketMeta) -> None:
        """The adopting ticket now has siblings: it opens its own issue; the imported one becomes the parent
        (`_link_parents` puts every ticket's issue under it)."""
        self._release(hp, row, "its tickets were revised into several, each with its own issue under this.")
        body = ticket_body(Path(project.workspace), meta, {})
        ref = self._host.create_issue(hp, f"{meta.id}: {meta.title}", body)
        self._host.set_issue_status(hp, ref.number, row.status)  # sync moves it on if the ticket moved
        self._repo.repoint(project.id, IssueRow(meta.id, ref.number, ref.url, row.status, _hash(body)))

    def _merge(
        self,
        project: Project,
        hp: HostProject,
        row: IssueRow,
        meta: TicketMeta,
        source: IssueSource,
    ) -> None:
        """The only ticket left under an imported issue closes its own issue and adopts the imported one."""
        self._host.comment_issue(hp, row.number, f"{LIMO_MARK}\n{meta.id} continues in #{source.number}.")
        self._host.close_issue(hp, row.number)
        body = ticket_body(Path(project.workspace), meta, {})
        comment = self._host.comment_issue(hp, source.number, _adopted_comment(meta.id, meta, body))
        self._host.set_issue_status(hp, source.number, row.status)
        adopted = IssueRow(meta.id, source.number, source.url, row.status, _hash(body), comment)
        self._repo.repoint(project.id, adopted)

    def _refresh(
        self, project: Project, hp: HostProject, row: IssueRow, ticket: tuple[TicketState, TicketMeta, str]
    ) -> int:
        """A ticket's issue follows its spec files and status; 1 if anything changed."""
        state, meta, body = ticket
        changed = 0
        if row.body_hash != _hash(body):
            if row.comment_id:  # an adopted issue: the human's description stays as it is
                text = _adopted_comment(state.id, meta, body)
                self._host.edit_issue_comment(hp, row.number, row.comment_id, text)
            else:
                self._host.set_issue_body(hp, row.number, body)
            self._repo.set_body_hash(project.id, state.id, _hash(body))
            changed = 1
        if row.status != state.status:
            self._host.set_issue_status(hp, row.number, state.status)
            self._repo.set_status(project.id, state.id, state.status)
            changed = 1
        return changed

    def _open(
        self,
        project: Project,
        hp: HostProject,
        ticket: tuple[TicketState, TicketMeta, str],
        spare: list[IssueRow],
    ) -> IssueRow:
        """A ticket whose planning started: it takes over a dropped ticket's issue (returned with that
        ticket's id), else opens a new issue (returned with ticket '')."""
        state, meta, body = ticket
        title = f"{state.id}: {meta.title}"
        if spare:
            old = spare.pop(0)
            self._host.set_issue_title(hp, old.number, title)
            self._host.set_issue_body(hp, old.number, body)
            self._host.set_issue_status(hp, old.number, state.status)
            text = f"The tickets were revised: this issue now tracks {state.id} instead of {old.ticket}."
            self._host.comment_issue(hp, old.number, f"{LIMO_MARK}\n{text}")
            self._repo.delete(project.id, old.ticket)
            self._repo.add(project.id, IssueRow(state.id, old.number, old.url, state.status, _hash(body)))
            return old
        ref = self._host.create_issue(hp, title, body)
        self._host.set_issue_status(hp, ref.number, state.status)
        self._repo.add(project.id, IssueRow(state.id, ref.number, ref.url, state.status, _hash(body)))
        return IssueRow("", ref.number, ref.url, state.status)

    def _drop_gone(self, project: Project, hp: HostProject, rows: dict[str, IssueRow], ids: set[str]) -> int:
        """Issues of tickets no map lists any more (Revise tickets dropped them) that no new ticket took over:
        labelled abandoned and closed."""
        gone = [(t, row) for t, row in rows.items() if t not in ids and row.status not in FINISHED]
        for ticket, row in gone:
            self._host.set_issue_status(hp, row.number, "abandoned")
            if not row.comment_id:  # an imported issue is the human's: only its label changes
                text = f"{LIMO_MARK}\nClosed: {ticket} was dropped when the tickets were revised."
                self._host.comment_issue(hp, row.number, text)
                self._host.close_issue(hp, row.number)
            self._repo.set_status(project.id, ticket, "abandoned")
        return len(gone)
