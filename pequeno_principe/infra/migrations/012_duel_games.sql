CREATE TABLE IF NOT EXISTS game_escrows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    first_id INTEGER NOT NULL,
    second_id INTEGER NOT NULL,
    amount INTEGER NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL DEFAULT 'active'
);
CREATE INDEX IF NOT EXISTS game_escrows_active ON game_escrows(status);
