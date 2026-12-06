-- What a review feedback run could not do itself (a "Needs you" item of its answer, or an MR setting the
-- host refused): shown on the Architecture page and in the Inbox until the human marks it done.
CREATE TABLE IF NOT EXISTS review_todos (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id),
  repo TEXT NOT NULL,
  subject TEXT NOT NULL,
  body TEXT NOT NULL,
  link TEXT,
  created_at TEXT NOT NULL,
  done_at TEXT
);
CREATE INDEX IF NOT EXISTS review_todos_subject ON review_todos (project_id, repo, subject, done_at);
