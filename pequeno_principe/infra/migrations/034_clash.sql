CREATE TABLE IF NOT EXISTS clash_deliveries (
    guild_id INTEGER NOT NULL,
    tournament_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, tournament_id)
);
