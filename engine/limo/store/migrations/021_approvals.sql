-- Manual mode (ADR-19, ADR-20): a project's approval mode, and one row per stage result held for a human.
ALTER TABLE projects ADD COLUMN approval_mode TEXT NOT NULL DEFAULT 'auto'
  CHECK (approval_mode IN ('auto', 'manual'));
CREATE TABLE approvals (
  run_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  stage TEXT NOT NULL CHECK (stage IN ('plan', 'build', 'verify', 'close')),
  result_status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  decided_at TEXT,
  attempt INTEGER NOT NULL DEFAULT 1,
  decision TEXT CHECK (decision IN ('approved', 'rejected', 'rerun', 'escalated')),
  note TEXT
);
CREATE INDEX approvals_ticket ON approvals (project_id, ticket, decided_at);
CREATE INDEX approvals_pending ON approvals (decided_at, created_at);
