-- Archive a requirement: it and its tickets leave the board, the runner and the inbox; nothing is deleted.
-- archived_closed: the issues and MRs archiving closed on the repo host (JSON), reopened on restore.
ALTER TABLE requirements ADD COLUMN archived_at TEXT;
ALTER TABLE requirements ADD COLUMN archived_closed TEXT;
