-- Labels set per repo in Settings: put on every MR/PR Limo opens in the repo (newline-separated).
CREATE TABLE IF NOT EXISTS repo_labels (
  project_id TEXT NOT NULL REFERENCES projects(id),
  repo TEXT NOT NULL,
  labels TEXT NOT NULL,
  PRIMARY KEY (project_id, repo)
);
