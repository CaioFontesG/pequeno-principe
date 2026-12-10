CREATE TABLE IF NOT EXISTS auto_responses (
    guild_id INTEGER NOT NULL,
    trigger TEXT NOT NULL,
    normalized TEXT NOT NULL,
    response TEXT NOT NULL,
    PRIMARY KEY (guild_id, normalized)
);
CREATE TABLE IF NOT EXISTS who_said_rewards (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    count INTEGER NOT NULL,
    last_at INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
