-- Features are gone: one board per project, work is grouped by requirement documents (RQ-n).
PRAGMA foreign_keys = OFF;

DROP INDEX IF EXISTS runs_project_feature_agent;
ALTER TABLE runs DROP COLUMN feature;
ALTER TABLE runs ADD COLUMN requirement TEXT;
CREATE INDEX runs_project_agent_requirement ON runs (project_id, agent, requirement);

DROP INDEX IF EXISTS usage_ticket_agent;
ALTER TABLE usage DROP COLUMN feature;
CREATE INDEX usage_ticket_agent ON usage (project_id, ticket, agent);

CREATE TABLE ticket_budgets_new (
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  agent TEXT NOT NULL,
  budget_micros INTEGER NOT NULL,
  PRIMARY KEY (project_id, ticket, agent)
);
INSERT OR REPLACE INTO ticket_budgets_new SELECT project_id, ticket, agent, budget_micros FROM ticket_budgets;
DROP TABLE ticket_budgets;
ALTER TABLE ticket_budgets_new RENAME TO ticket_budgets;

DROP INDEX IF EXISTS holds_open;
ALTER TABLE holds DROP COLUMN feature;
CREATE INDEX holds_open ON holds (project_id, cleared_at);

DROP INDEX IF EXISTS merge_requests_feature;
ALTER TABLE merge_requests DROP COLUMN feature;
CREATE INDEX merge_requests_open ON merge_requests (project_id, state);

CREATE TABLE issues_new (
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  number INTEGER NOT NULL,
  url TEXT NOT NULL,
  status TEXT NOT NULL,
  PRIMARY KEY (project_id, ticket)
);
INSERT OR IGNORE INTO issues_new SELECT project_id, ticket, number, url, status FROM issues;
DROP TABLE issues;
ALTER TABLE issues_new RENAME TO issues;

DROP INDEX IF EXISTS incidents_feature;
ALTER TABLE incidents DROP COLUMN feature;
CREATE INDEX incidents_open ON incidents (project_id, status);

DROP TABLE features;

CREATE TABLE requirements (
  project_id TEXT NOT NULL REFERENCES projects(id),
  id TEXT NOT NULL,
  status TEXT NOT NULL
    CHECK (status IN ('new', 'specifying', 'questions', 'ticketed', 'done', 'failed')),
  title TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (project_id, id)
);

PRAGMA foreign_keys = ON;
