-- A ticket issue linked under the issue its requirement was imported from (several tickets: that issue is their
-- parent); 0 when it has none.
ALTER TABLE issues ADD COLUMN parent INTEGER NOT NULL DEFAULT 0;
-- Imported issues the engine closed once every ticket under them was finished (each closed once).
CREATE TABLE IF NOT EXISTS closed_source_issues (
  project_id TEXT NOT NULL REFERENCES projects(id),
  number INTEGER NOT NULL,
  closed_at TEXT NOT NULL,
  PRIMARY KEY (project_id, number)
);
