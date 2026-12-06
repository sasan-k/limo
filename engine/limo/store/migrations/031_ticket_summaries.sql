-- The latest AI summary of each ticket's history (ticket details › Summarize): one row per ticket.
CREATE TABLE ticket_summaries (
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  text TEXT NOT NULL,
  model TEXT NOT NULL,
  cost_micros INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (project_id, ticket)
);
