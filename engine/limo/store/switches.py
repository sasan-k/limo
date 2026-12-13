"""Engine switches a person sets in Settings, kept in the database; each has its LIMO_* default."""

from datetime import UTC, datetime
from pathlib import Path

from limo.store.db import connect


class SwitchRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def get(self, name: str, default: bool) -> bool:
        conn = connect(self._db_path)
        try:
            row = conn.execute("SELECT enabled FROM engine_switches WHERE name = ?", (name,)).fetchone()
        finally:
            conn.close()
        return default if row is None else bool(row["enabled"])

    def set(self, name: str, enabled: bool) -> None:
        conn = connect(self._db_path)
        try:
            conn.execute(
                "INSERT INTO engine_switches (name, enabled, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(name) DO UPDATE SET enabled = excluded.enabled,"
                " updated_at = excluded.updated_at",
                (name, int(enabled), datetime.now(UTC).isoformat()),
            )
            conn.commit()
        finally:
            conn.close()
