-- A ticket that took over the issue its requirement was imported from: its status goes in one comment the engine
-- keeps editing (this id), never in the human's issue description.
ALTER TABLE issues ADD COLUMN comment_id TEXT NOT NULL DEFAULT '';
