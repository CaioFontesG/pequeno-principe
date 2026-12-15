CREATE TABLE IF NOT EXISTS tft_first_streaks (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    game TEXT NOT NULL,
    streak INTEGER NOT NULL DEFAULT 0 CHECK (streak >= 0),
    PRIMARY KEY (guild_id, user_id, game),
    FOREIGN KEY (guild_id, user_id, game) REFERENCES game_links (guild_id, user_id, game) ON DELETE CASCADE
);
