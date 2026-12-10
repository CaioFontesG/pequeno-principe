ALTER TABLE guild_settings ADD COLUMN guide_channel_id INTEGER;
CREATE TABLE IF NOT EXISTS guide_messages (
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, position)
);
