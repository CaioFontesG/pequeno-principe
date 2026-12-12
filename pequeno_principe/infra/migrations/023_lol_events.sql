CREATE TABLE IF NOT EXISTS game_event_preferences (
 guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, game TEXT NOT NULL,
 fun_enabled INTEGER NOT NULL DEFAULT 0 CHECK (fun_enabled IN (0, 1)),
 loss_streak INTEGER NOT NULL DEFAULT 0 CHECK (loss_streak >= 0),
 PRIMARY KEY (guild_id, user_id, game),
 FOREIGN KEY (guild_id, user_id, game) REFERENCES game_links ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS game_collector_snapshots (
 guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, game TEXT NOT NULL,
 collector TEXT NOT NULL, snapshot TEXT NOT NULL,
 PRIMARY KEY (guild_id, user_id, game, collector),
 FOREIGN KEY (guild_id, user_id, game) REFERENCES game_links ON DELETE CASCADE
);
