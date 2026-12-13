-- Model calls that are not agent runs, charged to a ticket (ticket details › Summarize): one row per call.
CREATE TABLE ticket_costs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id TEXT NOT NULL REFERENCES projects(id),
  ticket TEXT NOT NULL,
  agent TEXT NOT NULL,
  model TEXT NOT NULL,
  input_tokens INTEGER NOT NULL,
  output_tokens INTEGER NOT NULL,
  cache_read_tokens INTEGER NOT NULL,
  cache_write_tokens INTEGER NOT NULL,
  cost_micros INTEGER NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX ticket_costs_ticket ON ticket_costs (project_id, ticket);

-- Earlier Summarize calls: each ticket's latest summary is the only record left of them.
INSERT INTO ticket_costs (project_id, ticket, agent, model, input_tokens, output_tokens, cache_read_tokens,
  cache_write_tokens, cost_micros, created_at)
SELECT project_id, ticket, 'summary', model, 0, 0, 0, 0, cost_micros, created_at FROM ticket_summaries;

-- A ticket's token audit (auditor run, args audit=tkt-n) is charged to that ticket.
UPDATE usage SET ticket = UPPER(SUBSTR((SELECT args FROM runs WHERE runs.id = usage.run_id), 7))
WHERE ticket IS NULL AND agent = 'auditor'
  AND run_id IN (SELECT id FROM runs WHERE agent = 'auditor' AND args LIKE 'audit=tkt-%');
