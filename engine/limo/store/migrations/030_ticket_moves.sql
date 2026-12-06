-- Every ticket status change and why (written by `fx set`, which creates the same table): `by` is limo,
-- an agent (its run in run_id), or fx (a hand-run command); the board shows them as the ticket's history.
CREATE TABLE IF NOT EXISTS ticket_moves (
  scope TEXT NOT NULL,
  id TEXT NOT NULL,
  at TEXT NOT NULL,
  from_status TEXT NOT NULL,
  to_status TEXT NOT NULL,
  by TEXT NOT NULL,
  run_id TEXT,
  reason TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ticket_moves_ticket ON ticket_moves (scope, id);
