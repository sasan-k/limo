-- Tickets a human started building (Start build): they run beside the runner's own pick, outside the
-- active ticket limit, until done or abandoned
CREATE TABLE started_tickets (
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (project_id, ticket)
);
