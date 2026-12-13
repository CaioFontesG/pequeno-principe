import asyncio
import re
from dataclasses import replace

from pequeno_principe.domain.music_errors import MusicError


class YouTubeMixRecommender:
    def __init__(self, resolver, *, timeout=20):
        self.resolver = resolver
        self.timeout = timeout

    async def recommend(self, seed):
        if seed.extractor != "youtube" or not re.fullmatch(r"[A-Za-z0-9_-]{11}", seed.id):
            return []
        url = f"https://www.youtube.com/watch?v={seed.id}&list=RD{seed.id}"
        info = await asyncio.wait_for(
            self.resolver.extract(url, {"extract_flat": True, "playlistend": 25}), self.timeout
        )
        tracks = []
        for entry in (info or {}).get("entries", []):
            if not entry or not re.fullmatch(r"[A-Za-z0-9_-]{11}", entry.get("id") or ""):
                continue
            item = dict(entry)
            item.update(
                ie_key="Youtube", webpage_url=f"https://www.youtube.com/watch?v={item['id']}"
            )
            try:
                tracks.append(
                    replace(self.resolver.track_from_entry(item, 0), radio_seed_title=seed.title)
                )
            except MusicError:
                continue
        return tracks
