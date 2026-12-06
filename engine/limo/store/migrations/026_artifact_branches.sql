-- Branches that carry generated artifacts to review (no direct pushes to the default branch): an
-- architecture run's context/ (subject 'architecture', one open branch per repo until merged) and a
-- requirement document's files (subject 'RQ-n'). The MR is opened from the UI; merged unlocks the next step.
CREATE TABLE IF NOT EXISTS artifact_branches (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id TEXT NOT NULL REFERENCES projects(id),
  repo TEXT NOT NULL,
  subject TEXT NOT NULL,
  branch TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('open', 'merged', 'closed')),
  mr_number INTEGER,
  mr_url TEXT,
  pushed_at TEXT,
  error TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS artifact_branches_subject ON artifact_branches (project_id, repo, subject, id);
