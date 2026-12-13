-- Engine switches set in Settings (on top of their LIMO_* default), read live: e.g. 'triage' (new MR
-- feedback, a fix pass's questions and a stalled MR go to triage and the resolver before any person).
CREATE TABLE IF NOT EXISTS engine_switches (
  name TEXT PRIMARY KEY,
  enabled INTEGER NOT NULL,
  updated_at TEXT NOT NULL
);
