-- The head commit whose failed pipeline Limo ran again after a fix pass found nothing to change (a job that
-- timed out or flaked); 'failed:<sha>' once that retry failed too (the resolver decides from there).
ALTER TABLE merge_requests ADD COLUMN retried_sha TEXT NOT NULL DEFAULT '';
-- One incident per number of a ticket: two engines stepping at once (a restart) opened the same one twice.
DELETE FROM incidents WHERE rowid NOT IN (SELECT MIN(rowid) FROM incidents GROUP BY project_id, ticket, k);
CREATE UNIQUE INDEX incidents_one_k ON incidents (project_id, ticket, k);
