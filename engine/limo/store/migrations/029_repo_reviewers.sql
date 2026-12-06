-- Reviewers set per repo in Settings (host logins): asked to review and approve whenever Limo asks for a
-- review on one of the repo's MRs, along with whoever commented.
CREATE TABLE IF NOT EXISTS repo_reviewers (
  project_id TEXT NOT NULL REFERENCES projects(id),
  repo TEXT NOT NULL,
  reviewers TEXT NOT NULL,
  PRIMARY KEY (project_id, repo)
);
