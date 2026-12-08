-- A ticket that continues a branch already started on its requirement's imported issue: it works on that branch
-- (not limo/TKT-n) and, when the branch had an open MR/PR (pr), takes that MR/PR over.
CREATE TABLE IF NOT EXISTS ticket_branches (
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  requirement TEXT NOT NULL,
  branch TEXT NOT NULL,
  pr INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (project_id, ticket)
);
