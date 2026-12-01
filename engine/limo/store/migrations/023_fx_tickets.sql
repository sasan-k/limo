-- Ticket state is written by scripts/fx.py, which creates this table on first use; the engine reads it
-- (agent runs list, cards) before any ticket exists, so create it up front. Same schema as fx.
CREATE TABLE IF NOT EXISTS tickets (scope TEXT, id TEXT, status TEXT NOT NULL,
    build_tries INTEGER NOT NULL, plan_tries INTEGER NOT NULL, PRIMARY KEY (scope, id));
