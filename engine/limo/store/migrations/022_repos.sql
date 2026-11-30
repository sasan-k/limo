-- Several repos per project: the project's own clone is its first repo; more repos live here.
CREATE TABLE repos (
  project_id TEXT NOT NULL REFERENCES projects(id),
  name TEXT NOT NULL,
  git_url TEXT NOT NULL,
  host TEXT NOT NULL CHECK (host IN ('github', 'gitlab')),
  default_branch TEXT NOT NULL,
  workspace TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (project_id, name)
);
-- A part's MR/PR waits for its depends_on tickets before auto-merge is turned on.
ALTER TABLE merge_requests ADD COLUMN auto_merge_pending INTEGER NOT NULL DEFAULT 0;
