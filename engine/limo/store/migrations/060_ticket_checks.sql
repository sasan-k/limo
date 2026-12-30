-- QA and Docs before a push. One row per ticket: `round` numbers its QA rounds (work/qa/TKT-n/<round>/),
-- `fails` counts failed rounds in a row, `fix` is what Build must fix next (QA's findings or a person's note),
-- `cleared` lets the next push out (used up by it), `docs` is the last Docs result as JSON.
CREATE TABLE ticket_checks (
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  round INTEGER NOT NULL DEFAULT 0,
  fails INTEGER NOT NULL DEFAULT 0,
  fix TEXT,
  cleared INTEGER NOT NULL DEFAULT 0,
  docs TEXT,
  PRIMARY KEY (project_id, ticket)
);
-- A person's approval of the QA proof is an approval of stage 'qa' (SQLite cannot widen a CHECK in place).
CREATE TABLE approvals_new (
  run_id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  stage TEXT NOT NULL CHECK (stage IN ('plan', 'build', 'verify', 'close', 'qa')),
  result_status TEXT NOT NULL,
  created_at TEXT NOT NULL,
  decided_at TEXT,
  attempt INTEGER NOT NULL DEFAULT 1,
  decision TEXT CHECK (decision IN ('approved', 'rejected', 'rerun', 'escalated')),
  note TEXT
);
INSERT INTO approvals_new (run_id, project_id, ticket, stage, result_status, created_at, decided_at, attempt,
  decision, note)
  SELECT run_id, project_id, ticket, stage, result_status, created_at, decided_at, attempt, decision, note
  FROM approvals;
DROP TABLE approvals;
ALTER TABLE approvals_new RENAME TO approvals;
CREATE INDEX approvals_ticket ON approvals (project_id, ticket, decided_at);
CREATE INDEX approvals_pending ON approvals (decided_at, created_at);
