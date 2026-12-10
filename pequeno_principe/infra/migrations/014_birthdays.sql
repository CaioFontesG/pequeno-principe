CREATE TABLE IF NOT EXISTS birthdays (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
    day INTEGER NOT NULL, month INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id)
);
CREATE TABLE IF NOT EXISTS birthday_awards (
    guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, year INTEGER NOT NULL,
    PRIMARY KEY (guild_id, user_id, year)
);
