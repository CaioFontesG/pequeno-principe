CREATE TABLE IF NOT EXISTS bets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    creator_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    side_a TEXT NOT NULL,
    side_b TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    channel_id INTEGER,
    message_id INTEGER
);
CREATE INDEX IF NOT EXISTS bets_open ON bets (guild_id, status, id DESC);
CREATE TABLE IF NOT EXISTS bet_stakes (
    bet_id INTEGER NOT NULL REFERENCES bets(id),
    user_id INTEGER NOT NULL,
    side INTEGER NOT NULL CHECK (side IN (0, 1)),
    amount INTEGER NOT NULL CHECK (amount > 0),
    PRIMARY KEY (bet_id, user_id)
);
