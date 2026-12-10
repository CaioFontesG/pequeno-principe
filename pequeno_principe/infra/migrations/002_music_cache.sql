CREATE TABLE IF NOT EXISTS music_cache (
    key TEXT PRIMARY KEY,
    filename TEXT NOT NULL UNIQUE,
    size INTEGER NOT NULL CHECK(size >= 0),
    last_used REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS music_cache_last_used ON music_cache(last_used);
