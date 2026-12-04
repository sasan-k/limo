-- Which agent CLI runs agents and how it authenticates (ADR-23); one row, set from the Settings page.
CREATE TABLE IF NOT EXISTS agent_cli (id INTEGER PRIMARY KEY CHECK (id = 1), cli TEXT NOT NULL,
    auth TEXT NOT NULL, updated_at TEXT NOT NULL);
