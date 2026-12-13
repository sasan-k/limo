-- Who set a ticket's build model (a human on the ticket, or the resolver) and the resolver's one-line reason.
ALTER TABLE ticket_build_model ADD COLUMN source TEXT NOT NULL DEFAULT 'user';
ALTER TABLE ticket_build_model ADD COLUMN reason TEXT;
