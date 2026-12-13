-- The head commit on which Limo last asked the reviewers plainly to approve (green, nothing left to fix, no
-- approval for a while): once per head, so a reviewer who does not approve is not asked again and again.
ALTER TABLE merge_requests ADD COLUMN nudged_sha TEXT NOT NULL DEFAULT '';
