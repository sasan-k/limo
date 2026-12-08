-- A ticket's build model set by a human on the ticket; without a row the plan's pick (its `complexity:`) holds.
CREATE TABLE IF NOT EXISTS ticket_build_model (
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  model TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (project_id, ticket)
);
