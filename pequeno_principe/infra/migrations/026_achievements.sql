CREATE TABLE IF NOT EXISTS achievement_links (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, platform TEXT NOT NULL,
    player_id TEXT NOT NULL, name TEXT NOT NULL, linked_at TEXT NOT NULL,
    baselined INTEGER NOT NULL DEFAULT 0,
    privacy_blocked INTEGER NOT NULL DEFAULT 0, score INTEGER,
    PRIMARY KEY (guild_id, user_id, platform)
);
CREATE INDEX IF NOT EXISTS idx_achievement_links_platform ON achievement_links(platform);
CREATE TABLE IF NOT EXISTS achievement_titles (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, platform TEXT NOT NULL,
    title_id TEXT NOT NULL, name TEXT NOT NULL, unlocked INTEGER NOT NULL,
    score INTEGER, completed INTEGER NOT NULL, last_played TEXT,
    PRIMARY KEY (guild_id, user_id, platform, title_id),
    FOREIGN KEY (guild_id, user_id, platform) REFERENCES achievement_links(guild_id, user_id, platform) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS achievement_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    platform TEXT NOT NULL, key TEXT NOT NULL, kind TEXT NOT NULL, title_id TEXT,
    title_name TEXT, name TEXT, points INTEGER, rarity_percentage REAL, rarity TEXT,
    value INTEGER, occurred_at TEXT NOT NULL, delivered INTEGER NOT NULL DEFAULT 0,
    UNIQUE (guild_id, user_id, platform, key)
);
CREATE INDEX IF NOT EXISTS idx_achievement_events_pending ON achievement_events(delivered, platform, guild_id);
CREATE TABLE IF NOT EXISTS play_together_cooldowns (
    guild_id INTEGER NOT NULL, title_key TEXT NOT NULL, claimed_at TEXT NOT NULL,
    PRIMARY KEY (guild_id, title_key)
);
