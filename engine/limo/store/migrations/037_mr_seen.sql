-- The MR comments Limo has read, as JSON {comment id: hash of its body}: a comment edited since (a reviewer
-- that posts a placeholder and replaces it with its findings) counts as new.
ALTER TABLE merge_requests ADD COLUMN seen TEXT NOT NULL DEFAULT '';
