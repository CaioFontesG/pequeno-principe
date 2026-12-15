import logging
import time
from datetime import timedelta
from typing import Protocol

from pequeno_principe.domain.achievement_readiness import session_ready
from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    AchievementSession,
    group_sessions,
)
from pequeno_principe.domain.play_together import NowPlaying, PlayInvite
from pequeno_principe.domain.rewards import claims_for_achievement_events
from pequeno_principe.ports.achievement_repository import AchievementCycleRepository
from pequeno_principe.ports.game_stats import GameRateLimited, GameUnauthorized
from pequeno_principe.services.achievement_logging import AchievementWarnings

logger = logging.getLogger(__name__)


class AchievementPublisher(Protocol):
    # False means that no channel is configured; exceptions mean delivery failed.
    async def publish_session(
        self, session: AchievementSession, coins=None, delivered=None
    ) -> bool: ...
    async def publish_milestone(self, event: AchievementEvent) -> bool: ...
    async def publish_invite(self, invite: PlayInvite) -> bool: ...


class AchievementCycle:
    def __init__(
        self,
        platform,
        provider,
        repository: AchievementCycleRepository,
        collector,
        play_together,
        publisher,
        clock,
        *,
        monotonic=time.monotonic,
        rewards=None,
    ):
        self.platform, self.provider, self.repository = platform, provider, repository
        self.collector, self.play_together, self.publisher, self.clock = (
            collector,
            play_together,
            publisher,
            clock,
        )
        self.rewards = rewards
        self._last_poll = {}
        self._previous_playing = set()
        self.warnings = AchievementWarnings(monotonic)

    async def run(self):
        now = self.clock.now()
        links = await self.repository.links(self.platform)
        ids = list(dict.fromkeys(player.player_id for player in links))
        id_set = set(ids)
        self._last_poll = {key: value for key, value in self._last_poll.items() if key in id_set}
        presence_ok = True
        stopped = False
        try:
            presence = await self.provider.presences(ids) if ids else {}
        except GameUnauthorized as exc:
            presence, presence_ok, stopped = {}, False, True
            self.warnings.log(logger, logging.ERROR, self.platform, "presença", exc)
        except Exception as exc:
            presence, presence_ok = {}, False
            self.warnings.log(logger, logging.WARNING, self.platform, "presença", exc)
        active = {key for key, title in presence.items() if title}
        cache = {}
        ordered = sorted(
            links,
            key=lambda p: (
                p.player_id in self._last_poll,
                self._last_poll.get(p.player_id, p.linked_at),
                p.player_id,
                p.guild_id,
                p.user_id,
            ),
        )
        due = {
            p.player_id
            for p in ordered
            if p.player_id in active
            or p.player_id in self._previous_playing
            or p.player_id not in self._last_poll
            or now - self._last_poll[p.player_id] >= timedelta(hours=1)
        }
        attempted = set()
        for player in ordered:
            if stopped or player.player_id not in due:
                continue
            try:
                await self.collector.collect(player, cache)
                attempted.add(player.player_id)
            except GameUnauthorized as exc:
                stopped = True
                self.warnings.log(logger, logging.ERROR, self.platform, "coleta", exc)
            except GameRateLimited as exc:
                stopped = True
                self.warnings.log(logger, logging.WARNING, self.platform, "coleta", exc)
            except Exception as exc:
                attempted.add(player.player_id)
                self.warnings.log(logger, logging.WARNING, self.platform, "coleta", exc)
        for player_id in attempted:
            self._last_poll[player_id] = now
        if presence_ok:
            self._previous_playing = active
        invites = []
        if presence_ok:
            for guild in sorted({p.guild_id for p in links}):
                playing = [
                    NowPlaying(guild, p.user_id, self.platform, presence[p.player_id])
                    for p in links
                    if p.guild_id == guild and presence.get(p.player_id)
                ]
                invites.extend(await self.play_together.update(self.platform, guild, playing))
        for invite in invites:
            try:
                await self.publisher.publish_invite(invite)
            except Exception as exc:
                self.warnings.log(logger, logging.WARNING, self.platform, "publicação", exc)
                continue
        pending = await self.repository.pending(self.platform)
        ready = []
        for session in group_sessions(pending):
            # If presence is unavailable, only the time thresholds can establish readiness.
            playing = presence.get(session.player.player_id) if presence_ok else session.title_name
            if session_ready(session, playing, now):
                try:
                    if not await self._current(session.player):
                        continue
                    ready.append(session)
                    coins = None
                    if self.rewards is not None:
                        coins = await self.rewards.award(
                            claims_for_achievement_events(session.events)
                        )
                        if not await self._current(session.player):
                            continue

                    async def deliver(events):
                        for event in events:
                            await self.repository.mark_delivered(event)

                    if not await self.publisher.publish_session(session, coins, deliver):
                        await deliver(session.events)
                except Exception as exc:
                    self.warnings.log(logger, logging.WARNING, self.platform, "publicação", exc)
                    continue
        for event in pending:
            if event.kind == AchievementKind.MILESTONE:
                try:
                    if not await self._current(event.player):
                        continue
                    if self.rewards is None:
                        await self.publisher.publish_milestone(event)
                    else:
                        coins = await self.rewards.award(claims_for_achievement_events((event,)))
                        if not await self._current(event.player):
                            continue
                        await self.publisher.publish_milestone(event, coins)
                except Exception as exc:
                    self.warnings.log(logger, logging.WARNING, self.platform, "publicação", exc)
                    continue
                await self.repository.mark_delivered(event)
        return invites, ready

    async def _current(self, player):
        current = await self.repository.get_link(player.guild_id, player.user_id, player.platform)
        return current is not None and (current.player_id, current.linked_at) == (
            player.player_id,
            player.linked_at,
        )
