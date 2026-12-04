-- The models the agent CLI's API offers, fetched from its /v1/models on demand (ADR-23); one row.
CREATE TABLE IF NOT EXISTS model_list (id INTEGER PRIMARY KEY CHECK (id = 1), models TEXT NOT NULL,
    base_url TEXT NOT NULL, fetched_at TEXT NOT NULL);
