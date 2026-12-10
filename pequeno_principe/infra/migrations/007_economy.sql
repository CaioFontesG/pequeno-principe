CREATE TABLE IF NOT EXISTS economy_users (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    xp INTEGER NOT NULL DEFAULT 0, last_daily TEXT, streak INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS economy_days (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, day TEXT NOT NULL,
    messages INTEGER NOT NULL DEFAULT 0, voice_seconds INTEGER NOT NULL DEFAULT 0,
    eligible_seconds INTEGER NOT NULL DEFAULT 0, xp INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id, day)
);
CREATE INDEX IF NOT EXISTS economy_days_rank ON economy_days (guild_id, day, user_id);
