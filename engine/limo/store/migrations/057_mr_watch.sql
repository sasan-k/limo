-- What the latest MR check decided about handing the MR to the resolver (a stall), and when: shown on the
-- ticket every check, so a quiet MR says why nothing moves.
ALTER TABLE merge_requests ADD COLUMN watch TEXT NOT NULL DEFAULT '';
ALTER TABLE merge_requests ADD COLUMN watch_at TEXT NOT NULL DEFAULT '';
