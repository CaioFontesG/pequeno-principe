CREATE TABLE IF NOT EXISTS temp_nicknames (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    previous_nick TEXT,
    new_nick TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    retries INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_temp_nicknames_expiry ON temp_nicknames(expires_at);
