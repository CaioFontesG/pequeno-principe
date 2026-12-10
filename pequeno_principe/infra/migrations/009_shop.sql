CREATE TABLE IF NOT EXISTS shop_roles (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('cor', 'titulo')),
    role_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id, kind)
);
