CREATE TABLE IF NOT EXISTS weekly_match_results (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, game TEXT NOT NULL,
    match_id TEXT NOT NULL, queue TEXT NOT NULL, success INTEGER NOT NULL,
    placement INTEGER, main_choice TEXT, pentas INTEGER NOT NULL,
    points_change INTEGER, played_at TEXT NOT NULL,
    PRIMARY KEY (guild_id, user_id, game, match_id)
);
CREATE INDEX IF NOT EXISTS idx_weekly_matches_time ON weekly_match_results(played_at, guild_id);
CREATE INDEX IF NOT EXISTS idx_weekly_achievements_time ON achievement_events(occurred_at, guild_id);
CREATE TABLE IF NOT EXISTS weekly_summary_deliveries (
    guild_id INTEGER NOT NULL, iso_year INTEGER NOT NULL, iso_week INTEGER NOT NULL,
    PRIMARY KEY (guild_id, iso_year, iso_week)
);
