CREATE TABLE IF NOT EXISTS event_reminder_state (
    event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
    retry_at TEXT,
    abandoned INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS event_reminder_batches (
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    batch_number INTEGER NOT NULL,
    users TEXT NOT NULL,
    delivered INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (event_id, batch_number)
);
