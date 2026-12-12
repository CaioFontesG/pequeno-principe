import asyncio
from collections import OrderedDict
from datetime import datetime, timedelta

from pequeno_principe.domain.play_together import NowPlaying, PlayInvite, normalize_title
from pequeno_principe.ports.achievements import InviteCooldowns
from pequeno_principe.ports.core import Clock


class PlayTogetherService:
    def __init__(
        self,
        cooldowns: InviteCooldowns,
        clock: Clock,
        *,
        cooldown: timedelta = timedelta(hours=4),
        ttl: timedelta = timedelta(minutes=20),
        limit: int = 2048,
    ):
        if limit < 1:
            raise ValueError("limit must be positive")
        self._cooldowns, self._clock = cooldowns, clock
        self._cooldown, self._ttl, self._limit = cooldown, ttl, limit
        self._snapshots: OrderedDict[tuple[int, str], tuple[datetime, list[NowPlaying]]] = (
            OrderedDict()
        )
        self._lock = asyncio.Lock()

    async def update(
        self, platform: str, guild_id: int, playing: list[NowPlaying]
    ) -> list[PlayInvite]:
        async with self._lock:
            now = self._clock.now()
            for key, (updated, _) in list(self._snapshots.items()):
                if now - updated >= self._ttl:
                    del self._snapshots[key]
            snapshot = [
                p
                for p in playing
                if p.guild_id == guild_id
                and p.platform == platform
                and normalize_title(p.title_name)
            ]
            key = (guild_id, platform)
            self._snapshots.pop(key, None)
            self._snapshots[key] = (now, snapshot)
            while len(self._snapshots) > self._limit:
                self._snapshots.popitem(last=False)
            titles = {normalize_title(p.title_name) for p in snapshot}
            merged: dict[str, list[NowPlaying]] = {}
            for (server, _), (_, entries) in self._snapshots.items():
                if server == guild_id:
                    for entry in entries:
                        title = normalize_title(entry.title_name)
                        if title in titles:
                            merged.setdefault(title, []).append(entry)
            invites = []
            for title, entries in sorted(merged.items()):
                users = tuple(sorted({p.user_id for p in entries}))
                if len(users) >= 2 and await self._cooldowns.try_claim(
                    guild_id, title, now, self._cooldown
                ):
                    name = min(
                        (p.title_name.strip() for p in entries), key=lambda n: (n.casefold(), n)
                    )
                    invites.append(
                        PlayInvite(
                            guild_id, name, users, tuple(sorted({p.platform for p in entries}))
                        )
                    )
            return invites
