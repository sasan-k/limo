"""Migration 050: earlier Summarize calls and ticket token audits become the ticket's cost."""

import shutil
import sqlite3
from pathlib import Path

import pytest

from limo.store import db
from limo.store.db import connect, migrate


def _insert(conn: sqlite3.Connection, table: str, values: dict[str, object]) -> None:
    """Insert `values`, filling every other NOT NULL column without a default with a placeholder."""
    for _, name, kind, notnull, default, pk in conn.execute(f"PRAGMA table_info({table})"):
        if notnull and default is None and not pk and name not in values:
            values[name] = 0 if "INT" in str(kind).upper() else "x"
    cols = ", ".join(values)
    conn.execute(
        f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' * len(values))})",  # noqa: S608
        list(values.values()),
    )


def test_backfills_summaries_and_ticket_audits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = tmp_path / "migrations"
    before.mkdir()
    for sql in db.MIGRATIONS.glob("*.sql"):
        if int(sql.name.split("_", 1)[0]) < 50:
            shutil.copy(sql, before / sql.name)
    path = tmp_path / "state.db"
    real = db.MIGRATIONS
    monkeypatch.setattr(db, "MIGRATIONS", before)
    migrate(path)
    conn = connect(path)
    _insert(conn, "projects", {"id": "p1", "name": "shop", "host": "gitlab"})
    for run, args in (("r1", "audit=tkt-7"), ("r2", "audit=rq-1")):
        _insert(
            conn,
            "runs",
            {"id": run, "project_id": "p1", "agent": "auditor", "args": args, "status": "succeeded"},
        )
        _insert(conn, "usage", {"run_id": run, "project_id": "p1", "agent": "auditor", "cost_micros": 5})
    _insert(conn, "ticket_summaries", {"project_id": "p1", "ticket": "TKT-3", "model": "m", "cost_micros": 9})
    conn.commit()
    conn.close()

    monkeypatch.setattr(db, "MIGRATIONS", real)
    migrate(path)
    conn = connect(path)
    usage = conn.execute("SELECT run_id, ticket FROM usage ORDER BY run_id").fetchall()
    costs = conn.execute("SELECT ticket, agent, cost_micros FROM ticket_costs").fetchall()
    conn.close()
    assert [tuple(r) for r in usage] == [("r1", "TKT-7"), ("r2", None)]
    assert [tuple(r) for r in costs] == [("TKT-3", "summary", 9)]
