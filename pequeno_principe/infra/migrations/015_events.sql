CREATE TABLE IF NOT EXISTS events (
 id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
 creator_id INTEGER NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL, starts_at TEXT NOT NULL,
 message_id INTEGER, reminder_sent INTEGER NOT NULL DEFAULT 0, closed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS events_due ON events(closed, starts_at);
CREATE INDEX IF NOT EXISTS events_guild ON events(guild_id, closed, starts_at);
CREATE TABLE IF NOT EXISTS event_responses (
 event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
 user_id INTEGER NOT NULL, response TEXT NOT NULL CHECK(response IN ('vou','talvez','nao')),
 PRIMARY KEY(event_id, user_id)
);
