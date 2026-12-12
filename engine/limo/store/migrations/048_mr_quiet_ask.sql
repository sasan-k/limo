-- The review round whose answers went out with a re-review ask although the fix pass pushed no commit: one
-- such ask per streak of answers-only rounds (a second one in a row only posts the answers, so a reviewer
-- bot cannot keep the rounds going).
ALTER TABLE merge_requests ADD COLUMN quiet_asked INTEGER NOT NULL DEFAULT 0;
