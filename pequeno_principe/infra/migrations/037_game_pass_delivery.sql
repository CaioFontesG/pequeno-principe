CREATE TABLE IF NOT EXISTS game_pass_delivery (
    platform TEXT NOT NULL,
    product_id TEXT NOT NULL,
    guild_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (platform, product_id, guild_id)
);
CREATE INDEX IF NOT EXISTS game_pass_delivery_expiry ON game_pass_delivery(platform, created_at);
