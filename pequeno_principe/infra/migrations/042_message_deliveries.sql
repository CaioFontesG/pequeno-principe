CREATE TABLE IF NOT EXISTS message_deliveries (
    guild_id INTEGER NOT NULL,
    channel_key TEXT NOT NULL,
    batch_key TEXT NOT NULL,
    nonce TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('sending', 'sent')),
    message_id INTEGER,
    created_at TEXT NOT NULL,
    PRIMARY KEY (guild_id, channel_key, batch_key)
);
