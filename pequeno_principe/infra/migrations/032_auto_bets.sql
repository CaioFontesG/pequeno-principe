CREATE TABLE IF NOT EXISTS auto_bets (
    bet_id INTEGER PRIMARY KEY REFERENCES bets(id),
    guild_id INTEGER NOT NULL,
    game TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    puuid TEXT NOT NULL,
    platform TEXT NOT NULL,
    match_id TEXT NOT NULL,
    closes_at INTEGER NOT NULL,
    give_up_at INTEGER NOT NULL,
    resolved INTEGER NOT NULL DEFAULT 0,
    UNIQUE (guild_id, game, match_id)
);
CREATE INDEX IF NOT EXISTS auto_bets_pending ON auto_bets (resolved, closes_at, give_up_at);
CREATE TABLE IF NOT EXISTS auto_bet_players (
    bet_id INTEGER NOT NULL REFERENCES auto_bets(bet_id),
    user_id INTEGER NOT NULL,
    PRIMARY KEY (bet_id, user_id)
);
