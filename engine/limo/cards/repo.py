from dataclasses import dataclass
from pathlib import Path

from limo.agents.models import RunStatus
from limo.store.db import connect

LATEST_RUNS_SQL = """
SELECT r.agent, r.id AS run_id, p.name AS project, r.requirement, r.ticket, r.status, r.attempt,
  r.created_at, r.finished_at,
  (SELECT COALESCE(SUM(u.input_tokens + u.output_tokens + u.cache_read_tokens + u.cache_write_tokens), 0)
     FROM usage u WHERE u.run_id = r.id) AS tokens,
  (SELECT COALESCE(SUM(u.cost_micros), 0) FROM usage u
     WHERE CASE WHEN r.ticket IS NULL THEN u.run_id = r.id
       ELSE u.project_id = r.project_id AND u.ticket = r.ticket AND u.agent = r.agent END) AS cost_micros,
  EXISTS (SELECT 1 FROM incidents i
     WHERE i.project_id = r.project_id AND i.ticket = r.ticket
       AND r.id = COALESCE(i.run_id, (SELECT l.id FROM runs l
         WHERE l.project_id = r.project_id AND l.ticket = r.ticket AND l.agent != 'resolver'
         ORDER BY l.created_at DESC, l.rowid DESC LIMIT 1))
       AND (i.status = 'open' OR (i.status = 'needs_human' AND i.reply IS NULL))) AS has_incident
FROM (SELECT runs.*, ROW_NUMBER() OVER (PARTITION BY agent ORDER BY created_at DESC, rowid DESC) AS rn
      FROM runs) r
JOIN projects p ON p.id = r.project_id
WHERE r.rn = 1
"""


# Runs finished before end_status existed: a no-transition incident on the run means it stayed put; a resolver
# run between it and the ticket's next stage run means it ended blocked; else the next run's starting status.
RECENT_RUNS_SQL = """
SELECT r.id, p.name AS project, r.agent, r.requirement, r.ticket, r.status, r.attempt,
  r.created_at, r.finished_at, r.error, r.ticket_status AS from_status,
  COALESCE(r.end_status,
    (SELECT r.ticket_status FROM incidents i WHERE i.run_id = r.id AND i.trigger = 'no-transition'),
    (SELECT CASE WHEN EXISTS (SELECT 1 FROM runs x WHERE x.project_id = r.project_id AND x.ticket = r.ticket
         AND x.agent = 'resolver' AND x.created_at > r.created_at AND x.created_at < n.created_at)
       THEN 'blocked' ELSE n.ticket_status END
     FROM runs n WHERE n.project_id = r.project_id AND n.ticket = r.ticket
       AND n.agent != 'resolver' AND n.created_at > r.created_at ORDER BY n.created_at LIMIT 1),
    (SELECT t.status FROM tickets t WHERE t.scope = p.name AND t.id = r.ticket)) AS to_status,
  (SELECT i.action FROM incidents i WHERE i.resolver_run_id = r.id) AS action,
  (SELECT COALESCE(SUM(u.cost_micros), 0) FROM usage u WHERE u.run_id = r.id) AS cost_micros
FROM runs r JOIN projects p ON p.id = r.project_id
ORDER BY r.created_at DESC, r.rowid DESC
LIMIT ?
"""


@dataclass(frozen=True)
class RecentRunRow:
    id: str
    project: str
    agent: str
    requirement: str | None
    ticket: str | None
    status: RunStatus
    attempt: int
    created_at: str
    finished_at: str | None
    error: str | None
    from_status: str | None
    to_status: str | None
    action: str | None
    cost_micros: int


@dataclass(frozen=True)
class CardRow:
    agent: str
    run_id: str
    project: str
    requirement: str | None
    ticket: str | None
    status: RunStatus
    attempt: int
    created_at: str
    finished_at: str | None
    tokens: int
    cost_micros: int
    has_incident: bool


class CardRepo:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    def latest_runs(self) -> list[CardRow]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(LATEST_RUNS_SQL).fetchall()
        finally:
            conn.close()
        return [CardRow(**{**dict(row), "has_incident": bool(row["has_incident"])}) for row in rows]

    def recent_runs(self, limit: int) -> list[RecentRunRow]:
        conn = connect(self._db_path)
        try:
            rows = conn.execute(RECENT_RUNS_SQL, (limit,)).fetchall()
        finally:
            conn.close()
        return [RecentRunRow(**dict(row)) for row in rows]
