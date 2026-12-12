CREATE TABLE IF NOT EXISTS game_links (
 guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, game TEXT NOT NULL,
 name TEXT NOT NULL, tag TEXT NOT NULL, puuid TEXT NOT NULL, platform TEXT NOT NULL,
 baselined INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY (guild_id, user_id, game)
);
CREATE TABLE IF NOT EXISTS game_ranks (
 guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, game TEXT NOT NULL, queue TEXT NOT NULL,
 tier TEXT NOT NULL, division TEXT, points INTEGER NOT NULL,
 PRIMARY KEY (guild_id, user_id, game, queue),
 FOREIGN KEY (guild_id, user_id, game) REFERENCES game_links ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS game_processed_matches (
 seq INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
 game TEXT NOT NULL, match_id TEXT NOT NULL,
 UNIQUE (guild_id, user_id, game, match_id),
 FOREIGN KEY (guild_id, user_id, game) REFERENCES game_links ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS game_matches_latest ON game_processed_matches (guild_id, user_id, game, seq DESC);
CREATE TABLE IF NOT EXISTS game_channels (
 guild_id INTEGER NOT NULL, game TEXT NOT NULL, channel_id INTEGER NOT NULL,
 PRIMARY KEY (guild_id, game)
);
CREATE TABLE IF NOT EXISTS game_deliveries (
 guild_id INTEGER NOT NULL, game TEXT NOT NULL, key TEXT NOT NULL,
 PRIMARY KEY (guild_id, game, key)
);
