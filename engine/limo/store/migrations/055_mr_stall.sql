-- A stalled MR (two checks in a row with nothing new) goes to the resolver: the stuck state's key (head
-- commit + what the checks said), how many resolver tries it had, and until when the resolver asked to wait.
ALTER TABLE merge_requests ADD COLUMN stall_key TEXT NOT NULL DEFAULT '';
ALTER TABLE merge_requests ADD COLUMN stall_tries INTEGER NOT NULL DEFAULT 0;
ALTER TABLE merge_requests ADD COLUMN stall_wait_until TEXT NOT NULL DEFAULT '';
