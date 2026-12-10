CREATE TABLE IF NOT EXISTS followed_games (
    guild_id INTEGER NOT NULL, game_key TEXT NOT NULL, name TEXT NOT NULL,
    last_call INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (guild_id, game_key)
);
CREATE TABLE IF NOT EXISTS game_followers (
    guild_id INTEGER NOT NULL, game_key TEXT NOT NULL, user_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, game_key, user_id),
    FOREIGN KEY (guild_id, game_key) REFERENCES followed_games(guild_id, game_key) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS game_followers_member ON game_followers(guild_id, user_id);
CREATE TABLE IF NOT EXISTS game_callers (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, last_call INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
