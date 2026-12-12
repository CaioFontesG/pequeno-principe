import logging
from collections import deque
from dataclasses import replace

from pequeno_principe.domain.radio import eligible, title_key, track_artist

log = logging.getLogger(__name__)


class RadioSession:
    def __init__(self, recommender, max_duration):
        self.recommender, self.max_duration = recommender, max_duration
        self.seeds = deque(maxlen=3)
        self.recent = deque(maxlen=50)
        self.avoid = deque(maxlen=50)
        self.cache = {}
        self.failed = set()
        self.index = 0
        self.exhausted = False
        self.reason = None

    def started(self, track):
        self.recent.append(track)
        if not track.radio_seed_title:
            if track.extractor == "youtube":
                self.seeds.append(track)
            self.exhausted = False
            for key in self.failed:
                self.cache.pop(key, None)
            self.failed.clear()
            self.cache = {
                key: value
                for key, value in self.cache.items()
                if key in {seed.id for seed in self.seeds}
            }

    def reject(self, track):
        self.avoid.append((track.extractor, track.id))

    async def choose(self):
        seeds = list(self.seeds)
        if not seeds:
            self.exhausted = True
            self.reason = "sem referência"
            return None
        start = self.index % len(seeds)
        self.index += 1
        for seed in seeds[start:] + seeds[:start]:
            key = seed.id
            if key not in self.cache:
                try:
                    self.cache[key] = await self.recommender.recommend(seed)
                except Exception as exc:
                    log.warning("Falha ao buscar Mix: %s", type(exc).__name__)
                    self.cache[key] = []
                    self.failed.add(key)
            for track in self.cache[key]:
                if not eligible(track, self.max_duration):
                    continue
                if (track.extractor, track.id) in self.avoid:
                    continue
                if any(
                    (t.extractor, t.id) == (track.extractor, track.id)
                    or (
                        title_key(t)
                        and title_key(t) == title_key(track)
                        and track_artist(t) == track_artist(track)
                    )
                    for t in self.recent
                ):
                    continue
                artist = track_artist(track)
                if (
                    artist
                    and len(self.recent) >= 2
                    and all(track_artist(t) == artist for t in list(self.recent)[-2:])
                ):
                    continue
                return replace(track, requester_id=0, radio_seed_title=seed.title)
        self.exhausted = True
        self.reason = "falha" if self.failed else "filtradas"
        return None
