import logging

from pequeno_principe.domain.achievements import (
    SCORE_MILESTONES,
    AchievementEvent,
    AchievementKind,
)
from pequeno_principe.domain.images import https_url
from pequeno_principe.ports.achievement_repository import AchievementCollectorRepository
from pequeno_principe.ports.achievements import PrivacyRestricted
from pequeno_principe.ports.game_stats import GameNotFound, GameRateLimited, GameUnavailable
from pequeno_principe.services.achievement_logging import AchievementWarnings

logger = logging.getLogger(__name__)


class AchievementCollector:
    def __init__(
        self,
        provider,
        repository: AchievementCollectorRepository,
        clock,
        *,
        max_titles=5,
        milestones=SCORE_MILESTONES,
        empty_history_is_private=True,
        track_score: bool = False,
        images=None,
    ):
        self.provider, self.repository, self.clock = provider, repository, clock
        self.max_titles = max_titles
        self.milestones = milestones
        self.empty_history_is_private = empty_history_is_private
        self.track_score = track_score
        self.images = images
        self.warnings = AchievementWarnings()

    async def collect(self, player, cache=None):
        cache = {} if cache is None else cache
        baselined, privacy, score = await self.repository.state(player)
        baseline_score = score

        async def read(kind, *args):
            key = (player.platform, player.player_id, kind, *args)
            if key not in cache:
                cache[key] = await getattr(self.provider, kind)(player.player_id, *args)
            return cache[key]

        async def read_profile():
            key = (player.platform, player.player_id, "profile")
            if key not in cache:
                try:
                    await read("profile")
                except (GameRateLimited, GameUnavailable, GameNotFound) as exc:
                    self.warnings.log(logger, logging.WARNING, player.platform, "profile", exc)
                    cache[key] = None
            return cache[key]

        try:
            history = await read("recent_games")
            profile = (
                await read_profile()
                if self.track_score
                or (self.milestones and (not baselined or score is None))
                or (self.empty_history_is_private and not history and score is None)
                else None
            )
            effective_score = profile.score if profile and profile.score is not None else score
            if (
                self.empty_history_is_private
                and not history
                and effective_score
                and effective_score > 0
            ):
                await self.repository.set_state(player, baselined, True, score)
                return True
            if not baselined:
                saved_titles = await self.repository.titles(player)
                await self.repository.save_titles(
                    player,
                    [
                        title
                        for title in history
                        if title.title_id not in saved_titles
                        and (title.last_played is None or title.last_played <= player.linked_at)
                    ],
                )
                if not any(
                    title.last_played is not None and title.last_played > player.linked_at
                    for title in history
                ):
                    await self.repository.set_state(player, True, False, effective_score)
                    return False

            old_titles = await self.repository.titles(player)
            grown = any(
                t.score is not None
                and t.score
                > ((old_titles[t.title_id].score or 0) if t.title_id in old_titles else 0)
                for t in history
            )
            if grown and self.milestones:
                profile = await read_profile()
                if profile and profile.score is not None:
                    for value in (
                        v
                        for v in self.milestones
                        if score is not None and score < v <= profile.score
                    ):
                        await self.repository.insert_event(
                            AchievementEvent(
                                AchievementKind.MILESTONE,
                                player,
                                f"milestone:{value}",
                                self.clock.now(),
                                value=value,
                            )
                        )
                    score = profile.score
            if score is None and profile and profile.score is not None:
                score = profile.score
            if self.track_score:
                score = effective_score
            fetched = 0
            for title in history:
                old = old_titles.get(title.title_id)
                changed = (
                    old is not None
                    and (title.unlocked > old.unlocked or (title.score or 0) > (old.score or 0))
                ) or (
                    old is None
                    and (
                        (title.last_played is not None and title.last_played > player.linked_at)
                        or (title.last_played is None and title.unlocked > 0)
                    )
                )
                if changed:
                    if fetched >= self.max_titles:
                        continue
                    achievements = await read("achievements", title.title_id)
                    fetched += 1
                    for achievement in achievements:
                        if (
                            achievement.unlocked_at is not None
                            and achievement.unlocked_at > player.linked_at
                        ):
                            await self.repository.insert_event(
                                AchievementEvent(
                                    AchievementKind.ACHIEVEMENT,
                                    player,
                                    f"ach:{title.title_id}:{achievement.id}",
                                    achievement.unlocked_at,
                                    title.title_id,
                                    title.name,
                                    achievement.name,
                                    achievement.points,
                                    achievement.rarity_percentage,
                                    image_url=(
                                        await self.images.resolve(achievement, title)
                                        if self.images
                                        else https_url(achievement.icon_url)
                                    ),
                                    cover_url=https_url(title.cover_url),
                                    description=achievement.description,
                                )
                            )
                    completed_after_link = old is not None and not old.completed
                    if old is None:
                        completed_after_link = any(
                            achievement.unlocked_at is not None
                            and achievement.unlocked_at > player.linked_at
                            for achievement in achievements
                        )
                    if completed_after_link and title.completed:
                        await self.repository.insert_event(
                            AchievementEvent(
                                AchievementKind.COMPLETION,
                                player,
                                f"complete:{title.title_id}",
                                self.clock.now(),
                                title.title_id,
                                title.name,
                                image_url=(
                                    await self.images.resolve(None, title) if self.images else None
                                ),
                                cover_url=https_url(title.cover_url),
                            )
                        )
                if old is None or (
                    title.name,
                    title.unlocked,
                    title.score,
                    title.completed,
                    title.last_played,
                ) != (old.name, old.unlocked, old.score, old.completed, old.last_played):
                    await self.repository.save_title(player, title)
            await self.repository.set_state(player, True, False, score)
            return False
        except PrivacyRestricted:
            await self.repository.set_state(
                player, baselined, True, score if baselined else baseline_score
            )
            return True
