CREATE TABLE next_tickets (
  project_id TEXT PRIMARY KEY REFERENCES projects(id),
  ticket TEXT NOT NULL,
  created_at TEXT NOT NULL
);
