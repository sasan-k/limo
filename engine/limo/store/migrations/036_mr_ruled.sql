-- 1 once Limo has applied the repo's MR rules (title type(scope): title, assignee, labels) to the MR/PR; MRs
-- opened before those rules get them on their next check.
ALTER TABLE merge_requests ADD COLUMN ruled INTEGER NOT NULL DEFAULT 0;
