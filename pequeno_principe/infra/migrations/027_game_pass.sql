CREATE TABLE IF NOT EXISTS game_pass_seen (
    platform TEXT NOT NULL, product_id TEXT NOT NULL,
    PRIMARY KEY (platform, product_id)
);
CREATE TABLE IF NOT EXISTS game_pass_digest (
    platform TEXT PRIMARY KEY, last_announce TEXT NOT NULL
);
