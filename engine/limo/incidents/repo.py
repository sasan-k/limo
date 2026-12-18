import builtins
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from limo.incidents.models import IncidentRow
from limo.store.db import connect


@dataclass(frozen=True)
class Escalation:
    row: IncidentRow
    project: str
    created_at: str


_SELECT = (
    "SELECT id, ticket, k, trigger, status, run_id, resolver_run_id, action, note_pending,"
    " ask, reply, human_input, last_comment_id, detail FROM incidents"
)
_BY_PROJECT = _SELECT + " WHERE project_id = ? ORDER BY rowid"
_BY_ID = _SELECT + " WHERE id = ?"


REVIEW_ROUNDS = "review-rounds"  # an MR had as many review rounds as allowed: a person decides


class IncidentRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def add(self, project_id: str, row: IncidentRow) -> bool:
        """False when the ticket has an incident with that number already (another engine opened it at
        the same moment, around a restart): nothing is added."""
        conn = connect(self._db_path)
        try:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO incidents"
                " (id, project_id, ticket, k, trigger, status, run_id, resolver_run_id, action,"
                " human_input, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row.id,
                    project_id,
                    row.ticket,
                    row.k,
                    row.trigger,
                    row.status,
                    row.run_id,
                    row.resolver_run_id,
                    row.action,
                    1 if row.human_input else 0,
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return cursor.rowcount == 1

    def list(self, project_id: str) -> list[IncidentRow]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                _BY_PROJECT,
                (project_id,),
            ).fetchall()
        finally:
            conn.close()
        return [_row(row) for row in rows]

    def opened_at(self, project_id: str) -> dict[str, str]:
        """When each incident of the project was opened, by incident id."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT id, created_at FROM incidents WHERE project_id = ?", (project_id,)
            ).fetchall()
        finally:
            conn.close()
        return {str(row["id"]): str(row["created_at"]) for row in rows}

    def get(self, incident_id: str) -> IncidentRow | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                _BY_ID,
                (incident_id,),
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else _row(row)

    def open_for(self, project_id: str) -> builtins.list[IncidentRow]:
        return [row for row in self.list(project_id) if row.status == "open"]

    def awaiting_reply(self, project_id: str) -> builtins.list[IncidentRow]:
        return [row for row in self.list(project_id) if row.status == "needs_human" and row.reply is None]

    def replied(self, project_id: str) -> builtins.list[IncidentRow]:
        return [row for row in self.list(project_id) if row.status == "needs_human" and row.reply is not None]

    def escalations(self) -> builtins.list[Escalation]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT i.id, i.ticket, i.k, i.trigger, i.status, i.run_id, i.resolver_run_id, i.action,"
                " i.note_pending, i.ask, i.reply, i.human_input, i.last_comment_id, i.detail,"
                " p.name AS project, i.created_at"
                " FROM incidents i JOIN projects p ON p.id = i.project_id"
                " WHERE i.status = 'needs_human' AND i.reply IS NULL ORDER BY i.rowid"
            ).fetchall()
        finally:
            conn.close()
        result = []
        for r in rows:
            data = dict(r)
            project, created_at = data.pop("project"), data.pop("created_at")
            result.append(Escalation(_row(data), str(project), str(created_at)))
        return result

    def blocking_tickets(self, project_id: str) -> set[str]:
        return {
            row.ticket
            for row in self.list(project_id)
            if row.status == "open" or (row.status == "needs_human" and row.reply is None)
        }

    def resolver_count(self, project_id: str, ticket: str, since: str | None) -> int:
        """Resolver attempts on the ticket's own incidents since it last made progress: after `since`
        (its latest plan revision) and after the latest human reply. Earlier attempts do not count, nor
        triages of new MR feedback (nothing was stuck)."""
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM incidents WHERE project_id = ? AND ticket = ?"
                " AND resolver_run_id IS NOT NULL AND human_input = 0"
                " AND trigger NOT IN ('feedback', 'questions', 'stalled')"
                " AND created_at > ?"
                " AND rowid > COALESCE((SELECT MAX(rowid) FROM incidents WHERE project_id = ?"
                " AND ticket = ? AND human_input = 1), 0)",
                (project_id, ticket, since or "", project_id, ticket),
            ).fetchone()
        finally:
            conn.close()
        return int(row[0])

    def set_ask(self, incident_id: str, ask: str, detail: str | None = None) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE incidents SET ask = ?, detail = ? WHERE id = ?", (ask, detail, incident_id))
            conn.commit()
        finally:
            conn.close()

    def set_reply(self, incident_id: str, reply: str, comment_id: str | None) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE incidents SET reply = ?, last_comment_id = ? WHERE id = ?",
                (reply, comment_id, incident_id),
            )
            conn.commit()
        finally:
            conn.close()

    def next_k(self, project_id: str, ticket: str) -> int:
        """The ticket's next incident number: one past the highest (not the count: migration 051 removed
        duplicate numbers, leaving gaps, and count + 1 then hit a number in use on every try)."""
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT COALESCE(MAX(k), 0) + 1 FROM incidents WHERE project_id = ? AND ticket = ?",
                (project_id, ticket),
            ).fetchone()
        finally:
            conn.close()
        return int(row[0])

    def review_rounds(self, project_id: str, ticket: str) -> tuple[int, bool]:
        """(review-round escalations of the ticket so far, whether one is still open)."""
        rows = [r for r in self.list(project_id) if r.ticket == ticket and r.trigger == REVIEW_ROUNDS]
        return len(rows), any(r.status in ("open", "needs_human") for r in rows)

    def exists_for_run(self, project_id: str, ticket: str, trigger: str, run_id: str | None) -> bool:
        if run_id is None:
            return False
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT 1 FROM incidents WHERE project_id = ? AND ticket = ? AND trigger = ?"
                " AND run_id IS ? LIMIT 1",
                (project_id, ticket, trigger, run_id),
            ).fetchone()
        finally:
            conn.close()
        return row is not None

    def set_resolver_run(self, incident_id: str, run_id: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE incidents SET resolver_run_id = ? WHERE id = ?", (run_id, incident_id))
            conn.commit()
        finally:
            conn.close()

    def close(self, incident_id: str, status: str, action: str | None) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE incidents SET status = ?, action = ? WHERE id = ?", (status, action, incident_id)
            )
            conn.commit()
        finally:
            conn.close()

    def actions_for(self, project_id: str, ticket: str) -> builtins.list[str]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT action FROM incidents WHERE project_id = ? AND ticket = ?"
                " AND action IS NOT NULL ORDER BY rowid",
                (project_id, ticket),
            ).fetchall()
        finally:
            conn.close()
        return [str(row["action"]) for row in rows]

    def set_note_pending(self, incident_id: str, value: bool) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE incidents SET note_pending = ? WHERE id = ?", (1 if value else 0, incident_id)
            )
            conn.commit()
        finally:
            conn.close()

    def clear_notes(self, project_id: str, ticket: str) -> None:
        """No note of the ticket waits any more (the newest was just taken; older ones are out of date)."""
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE incidents SET note_pending = 0 WHERE project_id = ? AND ticket = ?",
                (project_id, ticket),
            )
            conn.commit()
        finally:
            conn.close()

    def decision_pending(self, project_id: str, ticket: str) -> bool:
        """The resolver is deciding about the ticket (an open incident) or decided and its stage run has not
        started yet (a pending note): nothing else may move the ticket meanwhile."""
        if ticket in self.blocking_tickets(project_id):
            return True
        return self.pending_note(project_id, ticket) is not None

    def pending_note(self, project_id: str, ticket: str) -> tuple[str, dict[str, Any]] | None:
        """The newest incident of the ticket whose note waits for the next stage run: (id, its action)."""
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT id, action FROM incidents WHERE project_id = ? AND ticket = ?"
                " AND note_pending = 1 ORDER BY rowid DESC LIMIT 1",
                (project_id, ticket),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        action = json.loads(row["action"] or "{}")
        return str(row["id"]), action if isinstance(action, dict) else {}


def _row(row: Any) -> IncidentRow:
    data = dict(row)
    return IncidentRow(
        **{
            **data,
            "note_pending": bool(data["note_pending"]),
            "human_input": bool(data["human_input"]),
        }
    )
