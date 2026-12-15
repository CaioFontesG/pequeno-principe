ALTER TABLE achievement_events ADD COLUMN image_url TEXT;
CREATE INDEX IF NOT EXISTS idx_achievement_events_title_image
    ON achievement_events(platform, title_id, seq DESC) WHERE image_url IS NOT NULL;
