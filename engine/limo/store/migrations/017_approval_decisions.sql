ALTER TABLE approvals ADD COLUMN attempt INTEGER NOT NULL DEFAULT 1;
ALTER TABLE approvals ADD COLUMN decision TEXT
  CHECK (decision IN ('approved', 'rejected', 'rerun', 'escalated'));
ALTER TABLE approvals ADD COLUMN note TEXT;
