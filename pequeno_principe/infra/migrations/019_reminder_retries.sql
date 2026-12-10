CREATE TABLE IF NOT EXISTS reminder_retries (
    reminder_id INTEGER PRIMARY KEY REFERENCES reminders(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL,
    retry_at TEXT NOT NULL
);
