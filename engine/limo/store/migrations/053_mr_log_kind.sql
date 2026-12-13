-- 'check': what one MR check decided about the ticket (sent to a fix pass, held, nothing to do and what it
-- waits for), one per check, folded when the same as the last check; 'event': everything else.
ALTER TABLE mr_log ADD COLUMN kind TEXT NOT NULL DEFAULT 'event';
