-- Repos whose MRs/PRs Limo opens with auto-merge on (Settings › repo); a repo without a row: off.
CREATE TABLE IF NOT EXISTS repo_auto_merge (
  project_id TEXT NOT NULL REFERENCES projects(id),
  repo TEXT NOT NULL,
  PRIMARY KEY (project_id, repo)
);
