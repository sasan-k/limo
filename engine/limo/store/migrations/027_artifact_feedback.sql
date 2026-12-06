-- The newest MR comment an Apply feedback run has handled; later comments are the feedback still open.
ALTER TABLE artifact_branches ADD COLUMN last_comment_id TEXT;
