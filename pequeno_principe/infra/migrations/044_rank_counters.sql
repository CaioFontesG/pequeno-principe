CREATE TABLE IF NOT EXISTS game_rank_metadata (
 guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, game TEXT NOT NULL, queue TEXT NOT NULL,
 wins INTEGER, losses INTEGER, points_known INTEGER NOT NULL,
 PRIMARY KEY (guild_id, user_id, game, queue),
 FOREIGN KEY (guild_id, user_id, game, queue) REFERENCES game_ranks ON DELETE CASCADE
);
