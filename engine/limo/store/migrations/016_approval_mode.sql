ALTER TABLE projects ADD COLUMN approval_mode TEXT NOT NULL DEFAULT 'auto'
  CHECK (approval_mode IN ('auto', 'manual'));
CREATE TABLE approvals (
  run_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id),
  feature TEXT NOT NULL,
  ticket TEXT NOT NULL,
  stage TEXT NOT NULL CHECK (stage IN ('plan', 'build', 'verify', 'close')),
  result_status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  decided_at TEXT
);
CREATE INDEX approvals_ticket ON approvals (project_id, feature, ticket, decided_at);
