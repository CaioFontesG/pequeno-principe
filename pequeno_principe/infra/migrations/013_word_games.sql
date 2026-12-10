CREATE TABLE IF NOT EXISTS word_game_rewards (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, kind TEXT NOT NULL,
    day TEXT NOT NULL, count INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id, kind)
);
