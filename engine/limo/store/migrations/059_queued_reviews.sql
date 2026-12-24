-- Feedback typed in Limo while a run of the ticket is under way: held here and sent to Build (as a review
-- report, the ticket to a fix pass) by the first step after that run ends.
CREATE TABLE queued_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    ticket TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX queued_reviews_ticket ON queued_reviews (project_id, ticket);
