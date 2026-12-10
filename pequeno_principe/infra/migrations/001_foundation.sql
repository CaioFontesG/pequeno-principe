CREATE TABLE IF NOT EXISTS guild_settings (
    guild_id INTEGER PRIMARY KEY,
    quotes_channel_id INTEGER,
    welcome_channel_id INTEGER,
    announcements_channel_id INTEGER
);
CREATE TABLE IF NOT EXISTS guild_command_sync (
    guild_id INTEGER PRIMARY KEY,
    command_hash TEXT NOT NULL
);
