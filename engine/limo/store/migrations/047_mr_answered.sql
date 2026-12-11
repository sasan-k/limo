-- The newest review round whose fix-pass answers were posted on the MR: answers reach the reviewer once,
-- also when the fix pass pushed no new commit (only questions).
ALTER TABLE merge_requests ADD COLUMN answered INTEGER NOT NULL DEFAULT 0;
