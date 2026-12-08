-- What each MR check did about merging (auto-merge on, refused and why, waiting, skipped), shown on the ticket.
-- The same line again only bumps last_at and tries, so a refusal retried every check stays one row.
CREATE TABLE IF NOT EXISTS mr_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  mr_id INTEGER NOT NULL REFERENCES merge_requests(id),
  at TEXT NOT NULL,
  last_at TEXT NOT NULL,
  tries INTEGER NOT NULL DEFAULT 1,
  text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS mr_log_mr ON mr_log (mr_id);
