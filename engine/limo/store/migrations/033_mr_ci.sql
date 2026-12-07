-- The review ask waiting for a green pipeline ('' none, 'new' a new MR, 'fix' after a fix pass), and the head
-- commit whose CI result was already acted on (so a red head sends one fix pass, not one per poll).
ALTER TABLE merge_requests ADD COLUMN ask_pending TEXT NOT NULL DEFAULT '';
ALTER TABLE merge_requests ADD COLUMN checked_sha TEXT NOT NULL DEFAULT '';
