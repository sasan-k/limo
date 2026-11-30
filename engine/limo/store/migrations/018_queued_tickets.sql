CREATE TABLE queued_tickets (
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (project_id, ticket)
);
INSERT INTO queued_tickets (project_id, ticket, created_at)
  SELECT project_id, ticket, created_at FROM next_tickets;
DROP TABLE next_tickets;
