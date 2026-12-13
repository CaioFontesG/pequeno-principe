CREATE TABLE IF NOT EXISTS deals_check (id INTEGER PRIMARY KEY CHECK(id=1), checked_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deals_digest (guild_id INTEGER NOT NULL, platform TEXT NOT NULL, product_ids TEXT NOT NULL, published_at TEXT NOT NULL, PRIMARY KEY(guild_id, platform));
CREATE TABLE IF NOT EXISTS deals_alerts (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, platform TEXT NOT NULL, deal_key TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(guild_id, user_id, platform, deal_key));
CREATE INDEX IF NOT EXISTS deals_alerts_created_at ON deals_alerts(created_at);
CREATE TABLE IF NOT EXISTS deals_optout (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, PRIMARY KEY(guild_id, user_id));
CREATE TABLE IF NOT EXISTS deals_titles (platform TEXT NOT NULL, name_key TEXT NOT NULL, product_id TEXT, name TEXT, checked_at TEXT NOT NULL, PRIMARY KEY(platform, name_key));
CREATE INDEX IF NOT EXISTS deals_titles_checked_at ON deals_titles(checked_at);
