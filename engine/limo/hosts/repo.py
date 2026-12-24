import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from limo.hosts.ports import MergeRequestRef
from limo.store.db import connect


@dataclass(frozen=True)
class NewMr:
    project_id: str
    ticket: str
    branch: str


@dataclass(frozen=True)
class MrRecord:
    id: int
    project_id: str
    ticket: str
    number: int
    url: str
    branch: str
    state: str
    last_review_id: str
    needs_push: bool
    auto_merge_pending: bool = False
    ask_pending: str = ""  # '' | 'new' | 'fix' | 'catchup': the review ask waits for a green pipeline
    checked_sha: str = ""  # the head commit whose CI result was already acted on
    ruled: bool = False  # the repo's MR rules (title, assignee, labels) were applied
    seen: str = ""  # JSON {comment id: body hash} of the comments read ('' : none recorded yet)
    approved: bool = False  # approved on the host at the last check
    auto_merge: str = ""  # '' not checked | on | off (repo setting) | waiting (depends_on) | refused
    auto_merge_error: str = ""  # the host's reason when refused
    asked_sha: str = ""  # the MR's head commit when its reviewers were last asked
    answered: int = 0  # the newest review round whose fix-pass answers were posted on the MR
    quiet_asked: int = 0  # the round whose answers re-asked the reviewers with no new commit
    retried_sha: str = ""  # the head whose failed pipeline was run again; 'failed:<sha>' once that failed too
    nudged_sha: str = ""  # the head on which the reviewers were last asked plainly to approve
    stall_key: str = ""  # the stuck state (head + what the checks said) last handed to the resolver
    stall_tries: int = 0  # resolver tries on that state
    stall_wait_until: str = ""  # the resolver asked to wait until then (ISO time)
    watch: str = ""  # what the latest check decided about a resolver hand-over (why not, or that it did)
    watch_at: str = ""  # when (ISO time)


@dataclass(frozen=True)
class MrLogLine:
    """One line of an MR's merge log: what a check did about merging; `tries` checks said the same."""

    number: int
    at: str
    last_at: str
    tries: int
    text: str
    kind: str = "event"


def _record(row: sqlite3.Row) -> MrRecord:
    data = dict(row)
    data["needs_push"] = bool(data["needs_push"])
    data["auto_merge_pending"] = bool(data["auto_merge_pending"])
    data["ruled"] = bool(data["ruled"])
    data["approved"] = bool(data["approved"])
    return MrRecord(**data)


class MergeRequestRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def add(self, new: NewMr, ref: MergeRequestRef) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO merge_requests"
                " (project_id, ticket, number, url, branch, state, last_review_id, needs_push,"
                " created_at) VALUES (?, ?, ?, ?, ?, 'open', '', 0, ?)",
                (
                    new.project_id,
                    new.ticket,
                    ref.number,
                    ref.url,
                    new.branch,
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def open_for(self, project_id: str) -> list[MrRecord]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT id, project_id, ticket, number, url, branch, state,"
                " last_review_id, needs_push, auto_merge_pending, ask_pending, checked_sha, ruled, seen,"
                " approved, auto_merge, auto_merge_error, asked_sha, answered, quiet_asked, retried_sha,"
                " nudged_sha, stall_key, stall_tries, stall_wait_until, watch, watch_at"
                " FROM merge_requests"
                " WHERE project_id = ? AND state = 'open' ORDER BY id",
                (project_id,),
            ).fetchall()
        finally:
            conn.close()
        return [_record(row) for row in rows]

    def latest_by_ticket(self, project_id: str) -> dict[str, MrRecord]:
        """Each ticket's newest MR/PR, in any state."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT id, project_id, ticket, number, url, branch, state,"
                " last_review_id, needs_push, auto_merge_pending, ask_pending, checked_sha, ruled, seen,"
                " approved, auto_merge, auto_merge_error, asked_sha, answered, quiet_asked, retried_sha,"
                " nudged_sha, stall_key, stall_tries, stall_wait_until, watch, watch_at"
                " FROM merge_requests"
                " WHERE project_id = ? ORDER BY id",
                (project_id,),
            ).fetchall()
        finally:
            conn.close()
        return {row["ticket"]: _record(row) for row in rows}

    def all_for_ticket(self, project_id: str, ticket: str) -> list[MrRecord]:
        """Every MR/PR of the ticket, any state, oldest first."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT id, project_id, ticket, number, url, branch, state,"
                " last_review_id, needs_push, auto_merge_pending, ask_pending, checked_sha, ruled, seen,"
                " approved, auto_merge, auto_merge_error, asked_sha, answered, quiet_asked, retried_sha,"
                " nudged_sha, stall_key, stall_tries, stall_wait_until, watch, watch_at"
                " FROM merge_requests"
                " WHERE project_id = ? AND ticket = ? ORDER BY id",
                (project_id, ticket),
            ).fetchall()
        finally:
            conn.close()
        return [_record(row) for row in rows]

    def open_for_ticket(self, project_id: str, ticket: str) -> MrRecord | None:
        for record in self.open_for(project_id):
            if record.ticket == ticket:
                return record
        return None

    def set_state(self, mr_id: int, state: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET state = ? WHERE id = ?", (state, mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_review(self, mr_id: int, last_review_id: str, needs_push: bool) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE merge_requests SET last_review_id = ?, needs_push = ? WHERE id = ?",
                (last_review_id, int(needs_push), mr_id),
            )
            conn.commit()
        finally:
            conn.close()

    def queue_review(self, project_id: str, ticket: str, text: str) -> None:
        """Hold feedback typed in Limo while a run of the ticket is under way."""
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO queued_reviews (project_id, ticket, text, created_at) VALUES (?, ?, ?, ?)",
                (project_id, ticket, text, datetime.now(UTC).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()

    def queued_reviews(self, project_id: str, ticket: str | None = None) -> dict[str, list[str]]:
        """The held feedback by ticket, oldest first."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT ticket, text FROM queued_reviews WHERE project_id = ? AND (? IS NULL OR ticket = ?)"
                " ORDER BY id",
                (project_id, ticket, ticket),
            ).fetchall()
        finally:
            conn.close()
        found: dict[str, list[str]] = {}
        for row in rows:
            found.setdefault(row["ticket"], []).append(row["text"])
        return found

    def clear_queued_reviews(self, project_id: str, ticket: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "DELETE FROM queued_reviews WHERE project_id = ? AND ticket = ?", (project_id, ticket)
            )
            conn.commit()
        finally:
            conn.close()

    def set_needs_push(self, mr_id: int, value: bool) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET needs_push = ? WHERE id = ?", (int(value), mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_auto_merge_pending(self, mr_id: int, value: bool) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET auto_merge_pending = ? WHERE id = ?", (int(value), mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_approved(self, mr_id: int, approved: bool) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET approved = ? WHERE id = ?", (int(approved), mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_auto_merge(self, mr_id: int, state: str, error: str = "") -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE merge_requests SET auto_merge = ?, auto_merge_error = ? WHERE id = ?",
                (state, error, mr_id),
            )
            conn.commit()
        finally:
            conn.close()

    def set_ask_pending(self, mr_id: int, value: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET ask_pending = ? WHERE id = ?", (value, mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_asked(self, mr_id: int, sha: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET asked_sha = ? WHERE id = ?", (sha, mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_answered(self, mr_id: int, k: int) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET answered = ? WHERE id = ?", (k, mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_stall(self, mr_id: int, key: str, tries: int, wait_until: str = "") -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE merge_requests SET stall_key = ?, stall_tries = ?, stall_wait_until = ? WHERE id = ?",
                (key, tries, wait_until, mr_id),
            )
            conn.commit()
        finally:
            conn.close()

    def set_watch(self, mr_id: int, text: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE merge_requests SET watch = ?, watch_at = ? WHERE id = ?",
                (text, datetime.now(UTC).isoformat(), mr_id),
            )
            conn.commit()
        finally:
            conn.close()

    def set_stall_wait(self, mr_id: int, wait_until: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET stall_wait_until = ? WHERE id = ?", (wait_until, mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_nudged(self, mr_id: int, sha: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET nudged_sha = ? WHERE id = ?", (sha, mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_quiet_asked(self, mr_id: int, k: int) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET quiet_asked = ? WHERE id = ?", (k, mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_retried(self, mr_id: int, value: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET retried_sha = ? WHERE id = ?", (value, mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_ruled(self, mr_id: int) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET ruled = 1 WHERE id = ?", (mr_id,))
            conn.commit()
        finally:
            conn.close()

    def set_checked(self, mr_id: int, sha: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET checked_sha = ? WHERE id = ?", (sha, mr_id))
            conn.commit()
        finally:
            conn.close()

    def set_seen(self, mr_id: int, seen: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE merge_requests SET seen = ? WHERE id = ?", (seen, mr_id))
            conn.commit()
        finally:
            conn.close()

    def log(self, mr_id: int, text: str, kind: str = "event") -> int:
        """Add a merge-log line; the same line as the MR's latest of its kind only bumps its last_at and
        tries. A check decision folds only into the newest line of the log: an event since starts a new one,
        so its count is the checks in a row with nothing new. Returns the line's count."""
        now = datetime.now(UTC).isoformat()
        conn = connect(self._db_path)
        try:
            if kind == "check":
                row = conn.execute(
                    "SELECT id, at, tries, text, kind FROM mr_log WHERE mr_id = ? ORDER BY id DESC LIMIT 1",
                    (mr_id,),
                ).fetchone()
                row = row if row is not None and row["kind"] == "check" else None
            else:
                row = conn.execute(
                    "SELECT id, at, tries, text FROM mr_log WHERE mr_id = ? AND kind = ?"
                    " ORDER BY id DESC LIMIT 1",
                    (mr_id, kind),
                ).fetchone()
            tries = 1
            if row is not None and row["text"] == text and kind == "event":
                tries = row["tries"] + 1
                conn.execute(
                    "UPDATE mr_log SET last_at = ?, tries = tries + 1 WHERE id = ?", (now, row["id"])
                )
            elif row is not None and row["text"] == text:
                tries = row["tries"] + 1
                conn.execute("DELETE FROM mr_log WHERE id = ?", (row["id"],))
                conn.execute(
                    "INSERT INTO mr_log (mr_id, at, last_at, tries, text, kind) VALUES (?, ?, ?, ?, ?, ?)",
                    (mr_id, row["at"], now, row["tries"] + 1, text, kind),
                )
            else:
                conn.execute(
                    "INSERT INTO mr_log (mr_id, at, last_at, text, kind) VALUES (?, ?, ?, ?, ?)",
                    (mr_id, now, now, text, kind),
                )
            conn.commit()
        finally:
            conn.close()
        return tries

    def log_for_ticket(self, project_id: str, ticket: str, limit: int = 50) -> list[MrLogLine]:
        """The merge log of every MR of the ticket, newest first."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT m.number, l.at, l.last_at, l.tries, l.text, l.kind FROM mr_log l"
                " JOIN merge_requests m ON m.id = l.mr_id"
                " WHERE m.project_id = ? AND m.ticket = ? ORDER BY l.id DESC LIMIT ?",
                (project_id, ticket, limit),
            ).fetchall()
        finally:
            conn.close()
        return [MrLogLine(**dict(row)) for row in rows]
