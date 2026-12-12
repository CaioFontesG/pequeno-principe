import asyncio
import logging
from collections import Counter, defaultdict
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pequeno_principe.domain.game_events import EventBatch, LolMatchResult
from pequeno_principe.domain.weekly_summary import WeeklyAchievement, WeeklyMatch
from pequeno_principe.ports.game_stats import EventPublisher
from pequeno_principe.ports.weekly_summary import WeeklyPublisher, WeeklyRepository

log = logging.getLogger(__name__)
ZONE = ZoneInfo("America/Sao_Paulo")


def window(now: datetime) -> tuple[datetime, datetime]:
    local = now.astimezone(ZONE)
    monday = local.date() - timedelta(days=local.weekday())
    start = datetime.combine(monday, time.min, ZONE)
    end = datetime.combine(monday + timedelta(days=6), time(21), ZONE)
    if local < end:
        start -= timedelta(days=7)
        end -= timedelta(days=7)
    return start.astimezone(UTC), end.astimezone(UTC)


class RecordingPublisher:
    def __init__(self, repository: WeeklyRepository, publisher: EventPublisher, clock):
        self.repository, self.publisher, self.clock = repository, publisher, clock

    async def publish(self, guild_id: int, game: str, batch: EventBatch) -> None:
        now = self.clock.now()
        rows = []
        for match in batch.matches:
            for result in match.results:
                if isinstance(result, LolMatchResult):
                    p = result.participant
                    success, placement, choice, pentas = p.win, None, p.champion, p.pentakills
                else:
                    trait = max(
                        result.traits, key=lambda t: (t.tier, t.units, t.name), default=None
                    )
                    success, placement, choice, pentas = (
                        result.placement <= 4,
                        result.placement,
                        trait.name if trait else None,
                        0,
                    )
                rows.append(
                    WeeklyMatch(
                        guild_id,
                        result.link.user_id,
                        game,
                        match.match_id,
                        match.queue.value,
                        success,
                        placement,
                        choice,
                        pentas,
                        result.points_change,
                        now,
                    )
                )
        await self.repository.record(rows)
        await self.publisher.publish(guild_id, game, batch)


def summarize(
    matches: list[WeeklyMatch], achievements: list[WeeklyAchievement]
) -> list[tuple[str, str]]:
    lines = []
    for game, label in (("lol", "LoL"), ("tft", "TFT")):
        data = [m for m in matches if m.game == game]
        if not data:
            continue
        counts = Counter(m.user_id for m in data)
        user, count = counts.most_common(1)[0]
        parts = [f"Mais partidas: <@{user}> ({count})"]
        eligible = [u for u, n in counts.items() if n >= 5]
        if eligible:
            best = max(
                eligible,
                key=lambda u: (
                    sum(m.success for m in data if m.user_id == u) / counts[u],
                    counts[u],
                    -u,
                ),
            )
            wins = sum(m.success for m in data if m.user_id == best)
            metric = "taxa de vitórias" if game == "lol" else "top 4"
            parts.append(f"Melhor {metric}: <@{best}> ({wins}/{counts[best]})")
        pentas = sum(m.pentas for m in data)
        if pentas:
            parts.append(f"Pentakills: {pentas}")
        choices = Counter(m.main_choice for m in data if m.main_choice)
        if choices:
            choice, n = choices.most_common(1)[0]
            parts.append(
                f"{'Campeão' if game == 'lol' else 'Sinergia'} da semana: {choice[:100]} ({n})"
            )
        points = defaultdict(int)
        for m in data:
            if m.points_change is not None:
                points[m.user_id] += m.points_change
        if points and max(points.values()) > 0:
            best = max(points, key=points.get)
            parts.append(f"Maior subida: <@{best}> (+{points[best]} PdL)")
        lines.append((label, "\n".join(parts)))
    if achievements:
        counts = Counter(a.user_id for a in achievements)
        user, n = counts.most_common(1)[0]
        points = sum(
            a.points or 0 for a in achievements if a.user_id == user and a.platform == "xbox"
        )
        parts = [f"Mais conquistas: <@{user}> ({n}; {points} G)"]
        rare = [a for a in achievements if a.rarity_percentage is not None]
        if rare:
            a = min(rare, key=lambda a: a.rarity_percentage)
            parts.append(
                f"Mais rara: {(a.name or 'Conquista')[:100]} — "
                f"{(a.title_name or 'jogo desconhecido')[:100]} ({a.rarity_percentage:g}%)"
            )
        games = Counter(a.title_name for a in achievements if a.title_name)
        if games:
            name, n = games.most_common(1)[0]
            parts.append(f"Jogo mais frequente: {name[:100]} ({n})")
        lines.append(("Xbox e Steam", "\n".join(parts)))
    return lines


class WeeklySummary:
    def __init__(self, repository: WeeklyRepository, publisher: WeeklyPublisher, clock):
        self.repository, self.publisher, self.clock = repository, publisher, clock

    async def tick(self) -> None:
        now = self.clock.now()
        await self.repository.prune(now - timedelta(days=60))
        start, end = window(now)
        if now - end >= timedelta(hours=24):
            return
        iso = start.astimezone(ZONE).isocalendar()
        for guild in await self.repository.guilds(start, end):
            try:
                if await self.repository.delivered(guild, iso.year, iso.week):
                    continue
                lines = summarize(
                    await self.repository.matches(guild, start, end),
                    await self.repository.achievements(guild, start, end),
                )
                if not lines or await self.publisher.publish_summary(guild, lines):
                    await self.repository.mark_delivered(guild, iso.year, iso.week)
            except Exception:
                log.exception("Falha ao publicar resumo semanal do servidor %s", guild)

    async def run(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("Falha no resumo semanal")
            now = self.clock.now()
            _, last = window(now)
            next_due = last + timedelta(days=7)
            # Retry failures during the catch-up window without a tight poll.
            delay = 300 if now - last < timedelta(hours=24) else (next_due - now).total_seconds()
            await asyncio.sleep(max(1, delay))
