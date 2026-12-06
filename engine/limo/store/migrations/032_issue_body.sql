-- The hash of the description Limo last wrote on each ticket's issue: the body is rewritten when it changes.
ALTER TABLE issues ADD COLUMN body_hash TEXT NOT NULL DEFAULT '';
