CREATE TABLE IF NOT EXISTS achievement_rewards (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    source TEXT NOT NULL,
    key TEXT NOT NULL,
    amount INTEGER NOT NULL CHECK (amount > 0),
    granted INTEGER NOT NULL CHECK (granted >= 0),
    reason TEXT NOT NULL,
    day TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (guild_id, user_id, source, key)
);
CREATE INDEX IF NOT EXISTS achievement_rewards_daily
    ON achievement_rewards (guild_id, user_id, day);
