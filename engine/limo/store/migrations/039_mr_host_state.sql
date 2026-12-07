-- What the last MR check saw: approved on the host, and auto-merge's state ('' not checked | on | off (repo
-- setting) | waiting (depends_on not done) | refused) with the host's reason when refused.
ALTER TABLE merge_requests ADD COLUMN approved INTEGER NOT NULL DEFAULT 0;
ALTER TABLE merge_requests ADD COLUMN auto_merge TEXT NOT NULL DEFAULT '';
ALTER TABLE merge_requests ADD COLUMN auto_merge_error TEXT NOT NULL DEFAULT '';
