import logging
import time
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
from pequeno_principe.ports.messages import Delivery
from pequeno_principe.ports.polling import PollingSchedule
from pequeno_principe.services.achievement_logging import AchievementWarnings
from pequeno_principe.services.polling_schedules import FixedIntervalSchedule

logger = logging.getLogger(__name__)


class AchievementPublisher(Protocol):
    # Canal nunca configurado descarta; canal indisponível mantém pendente.
    async def publish_session(
        self, session: AchievementSession, coins=None, delivered=None
    ) -> Delivery: ...
    async def publish_milestone(self, event: AchievementEvent, coins=None) -> Delivery: ...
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
        schedule: PollingSchedule | None = None,
    ):
        self.platform, self.provider, self.repository = platform, provider, repository
        self.collector, self.play_together, self.publisher, self.clock = (
            collector,
            play_together,
            publisher,
            clock,
        )
        self.rewards = rewards
        self.schedule = schedule if schedule is not None else FixedIntervalSchedule(600)
        self._presence = {}
        self._presence_ok = False
        self.warnings = AchievementWarnings(monotonic)

    async def run(self):
        now = self.clock.now()
        links = await self.repository.links(self.platform)
        ids = list(dict.fromkeys(player.player_id for player in links))
        ts = now.timestamp()
        self.schedule.forget_except(ids)
        stopped = False
        fresh_presence = False
        if self.schedule.presence_due(ts):
            try:
                presence = await self.provider.presences(ids) if ids else {}
            except GameUnauthorized as exc:
                presence, stopped = None, True
                self.warnings.log(logger, logging.ERROR, self.platform, "presença", exc)
            except Exception as exc:
                presence = None
                self.warnings.log(logger, logging.WARNING, self.platform, "presença", exc)
            self.schedule.observe_presence(presence, ts)
            if presence is not None:
                self._presence, self._presence_ok = presence, True
                fresh_presence = True
            else:
                self._presence_ok = False
        cache = {}
        attempted = set()
        for player in self.schedule.due(links, ts):
            if stopped:
                break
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
        self.schedule.attempted(attempted, ts)
        invites = []
        if fresh_presence:
            for guild in sorted({p.guild_id for p in links}):
                playing = [
                    NowPlaying(guild, p.user_id, self.platform, self._presence[p.player_id])
                    for p in links
                    if p.guild_id == guild and self._presence.get(p.player_id)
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
            playing = (
                self._presence.get(session.player.player_id)
                if self._presence_ok
                else session.title_name
            )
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

                    if (
                        await self.publisher.publish_session(session, coins, deliver)
                        is Delivery.NOT_CONFIGURED
                    ):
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
                        result = await self.publisher.publish_milestone(event)
                    else:
                        coins = await self.rewards.award(claims_for_achievement_events((event,)))
                        if not await self._current(event.player):
                            continue
                        result = await self.publisher.publish_milestone(event, coins)
                except Exception as exc:
                    self.warnings.log(logger, logging.WARNING, self.platform, "publicação", exc)
                    continue
                if result in (Delivery.DONE, Delivery.NOT_CONFIGURED):
                    await self.repository.mark_delivered(event)
        return invites, ready

    async def _current(self, player):
        current = await self.repository.get_link(player.guild_id, player.user_id, player.platform)
        return current is not None and (current.player_id, current.linked_at) == (
            player.player_id,
            player.linked_at,
        )
