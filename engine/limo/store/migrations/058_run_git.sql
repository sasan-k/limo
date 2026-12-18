-- A build run's git state when it ended: files it left uncommitted, commits it made, and local commits of
-- the branch not on origin yet. Shown on the run, so a fix that never reached the MR is visible.
CREATE TABLE run_git (
  run_id TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
  uncommitted INTEGER NOT NULL,
  files TEXT NOT NULL DEFAULT '',
  commits INTEGER NOT NULL,
  unpushed INTEGER
);
