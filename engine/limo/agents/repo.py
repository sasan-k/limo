from datetime import UTC, datetime
from pathlib import Path

from limo.agents.models import FinishedCall, Run, RunGit, RunStatus, ToolCall
from limo.store.db import connect

_BY_REQUIREMENT = (
    "SELECT r.id, p.name AS project, r.agent, r.requirement, r.ticket, r.status, r.model,"
    " r.output, r.error, r.created_at, r.finished_at, r.args, r.ticket_status, r.note, r.attempt,"
    " r.end_status"
    " FROM runs r JOIN projects p ON p.id = r.project_id"
    " WHERE r.project_id = ? AND r.requirement = ? ORDER BY r.created_at DESC"
)
_BY_TICKET = (
    "SELECT r.id, p.name AS project, r.agent, r.requirement, r.ticket, r.status, r.model,"
    " r.output, r.error, r.created_at, r.finished_at, r.args, r.ticket_status, r.note, r.attempt,"
    " r.end_status"
    " FROM runs r JOIN projects p ON p.id = r.project_id"
    " WHERE r.project_id = ? AND r.ticket = ? ORDER BY r.created_at DESC"
)
_BY_ARGS = (
    "SELECT r.id, p.name AS project, r.agent, r.requirement, r.ticket, r.status, r.model,"
    " r.output, r.error, r.created_at, r.finished_at, r.args, r.ticket_status, r.note, r.attempt,"
    " r.end_status"
    " FROM runs r JOIN projects p ON p.id = r.project_id"
    " WHERE r.project_id = ? AND r.agent = ? AND r.args = ? ORDER BY r.created_at DESC"
)
_BY_AGENT = (
    "SELECT r.id, p.name AS project, r.agent, r.requirement, r.ticket, r.status, r.model,"
    " r.output, r.error, r.created_at, r.finished_at, r.args, r.ticket_status, r.note, r.attempt,"
    " r.end_status"
    " FROM runs r JOIN projects p ON p.id = r.project_id"
    " WHERE r.project_id = ? AND r.agent = ? ORDER BY r.created_at DESC LIMIT ?"
)


class RunRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def insert(self, run: Run, project_id: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO runs"
                " (id, project_id, agent, requirement, ticket, status, model, output, error,"
                " created_at, finished_at, args, ticket_status, note, attempt)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run.id,
                    project_id,
                    run.agent,
                    run.requirement,
                    run.ticket,
                    run.status,
                    run.model,
                    run.output,
                    run.error,
                    run.created_at,
                    run.finished_at,
                    run.args,
                    run.ticket_status,
                    run.note,
                    run.attempt,
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def get(self, run_id: str) -> Run | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT r.id, p.name AS project, r.agent, r.requirement, r.ticket, r.status, r.model,"
                " r.output, r.error, r.created_at, r.finished_at, r.args, r.ticket_status, r.note,"
                " r.attempt, r.end_status"
                " FROM runs r JOIN projects p ON p.id = r.project_id WHERE r.id = ?",
                (run_id,),
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else Run(**dict(row))

    def latest_for_requirement(self, project_id: str, agent: str, requirement: str) -> Run | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT r.id, p.name AS project, r.agent, r.requirement, r.ticket, r.status, r.model,"
                " r.output, r.error, r.created_at, r.finished_at, r.args, r.ticket_status, r.note,"
                " r.attempt, r.end_status"
                " FROM runs r JOIN projects p ON p.id = r.project_id"
                " WHERE r.project_id = ? AND r.agent = ? AND r.requirement = ?"
                " ORDER BY r.created_at DESC LIMIT 1",
                (project_id, agent, requirement),
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else Run(**dict(row))

    def for_requirement(self, project_id: str, requirement: str) -> list[Run]:
        return self._newest_first(_BY_REQUIREMENT, project_id, requirement)

    def for_ticket(self, project_id: str, ticket: str) -> list[Run]:
        return self._newest_first(_BY_TICKET, project_id, ticket)

    def with_args(self, project_id: str, agent: str, args: str) -> list[Run]:
        """The agent's runs with exactly these args, newest first (batch plans, audits of one scope)."""
        return self._newest_first(_BY_ARGS, project_id, agent, args)

    def for_agent(self, project_id: str, agent: str, limit: int) -> list[Run]:
        return self._newest_first(_BY_AGENT, project_id, agent, limit)

    def _newest_first(self, query: str, project_id: str, *values: str | int) -> list[Run]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(query, (project_id, *values)).fetchall()
        finally:
            conn.close()
        return [Run(**dict(row)) for row in rows]

    def latest_for_ticket(self, project_id: str, ticket: str) -> Run | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT r.id, p.name AS project, r.agent, r.requirement, r.ticket, r.status, r.model,"
                " r.output, r.error, r.created_at, r.finished_at, r.args, r.ticket_status, r.note,"
                " r.attempt, r.end_status"
                " FROM runs r JOIN projects p ON p.id = r.project_id"
                " WHERE r.project_id = ? AND r.ticket = ? AND r.agent != 'resolver'"
                " ORDER BY r.created_at DESC LIMIT 1",
                (project_id, ticket),
            ).fetchone()
        finally:
            conn.close()
        return None if row is None else Run(**dict(row))

    def active_older_than(self, project_id: str, cutoff_iso: str) -> list[str]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT id FROM runs WHERE project_id = ? AND status IN ('queued', 'running')"
                " AND created_at < ?",
                (project_id, cutoff_iso),
            ).fetchall()
        finally:
            conn.close()
        return [str(row["id"]) for row in rows]

    def set_status(self, run_id: str, status: RunStatus) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute("UPDATE runs SET status = ? WHERE id = ?", (status, run_id))
            conn.commit()
        finally:
            conn.close()

    def finish(
        self,
        run_id: str,
        status: RunStatus,
        output: str | None,
        error: str | None,
    ) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE runs SET status = ?, output = ?, error = ?, finished_at = ?,"
                " end_status = (SELECT t.status FROM tickets t JOIN projects p ON t.scope = p.name"
                " WHERE p.id = runs.project_id AND t.id = runs.ticket)"
                " WHERE id = ? AND status IN ('queued', 'running')",
                (status, output, error, datetime.now(UTC).isoformat(), run_id),
            )
            conn.commit()
        finally:
            conn.close()

    def set_git(self, run_id: str, git: RunGit) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT OR REPLACE INTO run_git (run_id, uncommitted, files, commits, unpushed)"
                " VALUES (?, ?, ?, ?, ?)",
                (run_id, git.uncommitted, "\n".join(git.files), git.commits, git.unpushed),
            )
            conn.commit()
        finally:
            conn.close()

    def git(self, run_id: str) -> RunGit | None:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT uncommitted, files, commits, unpushed FROM run_git WHERE run_id = ?", (run_id,)
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        files = [f for f in str(row["files"]).split("\n") if f]
        return RunGit(
            uncommitted=row["uncommitted"], files=files, commits=row["commits"], unpushed=row["unpushed"]
        )

    def count_attempts(self, project_id: str, requirement: str | None, ticket: str | None, agent: str) -> int:
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM runs"
                " WHERE project_id = ? AND requirement IS ? AND ticket IS ? AND agent = ?",
                (project_id, requirement, ticket, agent),
            ).fetchone()
        finally:
            conn.close()
        return int(row[0])

    def active_runs(self) -> list[tuple[str, str, str | None]]:
        """(run id, project id, ticket) of every queued or running run."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT id, project_id, ticket FROM runs WHERE status IN ('queued', 'running')"
            ).fetchall()
        finally:
            conn.close()
        return [(str(row["id"]), str(row["project_id"]), row["ticket"]) for row in rows]

    def agent_active(self, agent: str) -> bool:
        """A run of the agent is queued or running, on any project."""
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT 1 FROM runs WHERE agent = ? AND status IN ('queued', 'running') LIMIT 1", (agent,)
            ).fetchone()
        finally:
            conn.close()
        return row is not None

    def interrupt(self, run_id: str) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "UPDATE runs SET status = 'interrupted', error = 'interrupted by restart', finished_at = ?"
                " WHERE id = ? AND status IN ('queued', 'running')",
                (datetime.now(UTC).isoformat(), run_id),
            )
            conn.commit()
        finally:
            conn.close()

    def last_tool_seq(self, run_id: str) -> int:
        """The run's highest tool-call number so far (0: none); a run's later sessions count on from it."""
        conn = connect(self._db_path)
        try:
            row = conn.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM tool_calls WHERE run_id = ?", (run_id,)
            ).fetchone()
        finally:
            conn.close()
        return int(row[0])

    def add_tool_call(self, run_id: str, call: ToolCall) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO tool_calls (run_id, seq, name, target, status, summary, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    call.seq,
                    call.name,
                    call.target,
                    call.status,
                    call.summary,
                    datetime.now(UTC).isoformat(),
                ),
            )
            conn.commit()
        finally:
            conn.close()

    def tool_calls(self, run_id: str) -> list[ToolCall]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT seq, name, target, status, summary FROM tool_calls WHERE run_id = ? ORDER BY seq, id",
                (run_id,),
            ).fetchall()
        finally:
            conn.close()
        return [ToolCall(**dict(row)) for row in rows]

    def last_tool_calls(self, run_id: str, n: int) -> list[FinishedCall]:
        """The run's latest `n` recorded tool calls, oldest first, with when each was recorded."""
        conn = connect(self._db_path)
        try:
            rows = conn.execute(
                "SELECT seq, name, target, status, summary, created_at AS at FROM tool_calls"
                " WHERE run_id = ? ORDER BY id DESC LIMIT ?",
                (run_id, n),
            ).fetchall()
        finally:
            conn.close()
        return [FinishedCall(**dict(row)) for row in reversed(rows)]

    def tool_call_count(self, run_id: str) -> int:
        conn = connect(self._db_path)
        try:
            row = conn.execute("SELECT COUNT(*) FROM tool_calls WHERE run_id = ?", (run_id,)).fetchone()
            return int(row[0])
        finally:
            conn.close()

    def active_count(self) -> int:
        conn = connect(self._db_path)
        try:
            row = conn.execute("SELECT COUNT(*) FROM runs WHERE status IN ('queued', 'running')").fetchone()
        finally:
            conn.close()
        return int(row[0])
