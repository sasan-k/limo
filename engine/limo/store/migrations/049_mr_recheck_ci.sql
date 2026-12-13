-- Open MRs whose head was marked checked while its pipeline still ran never saw that pipeline fail (no fix
-- pass, no review ask: stuck in review). Check every open MR's head again once.
UPDATE merge_requests SET checked_sha = '' WHERE state = 'open';
