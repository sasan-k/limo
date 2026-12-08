-- The MR's head commit when its reviewers were last asked: a push that changed nothing does not ask again.
ALTER TABLE merge_requests ADD COLUMN asked_sha TEXT NOT NULL DEFAULT '';
