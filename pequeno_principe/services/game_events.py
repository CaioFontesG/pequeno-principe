import logging
import time
from collections import defaultdict
from dataclasses import replace

from pequeno_principe.domain.game_events import (
    EventBatch,
    LolMatchResult,
    LolSpecialEvent,
    MatchResult,
    Promotion,
    RankedMatchEvent,
    SnapshotDiff,
    SnapshotUpdate,
    TftThreeStarEvent,
)
from pequeno_principe.domain.game_stats import LolParticipant, Participant, Rank, RatedRank, Tier
from pequeno_principe.domain.lol_queues import play_queue
from pequeno_principe.ports.game_events import MatchSummarizer
from pequeno_principe.ports.tft_unit_catalog import TftUnitCatalog
from pequeno_principe.warning_limiter import WarningLimiter

logger = logging.getLogger(__name__)


def attributable_points(snapshot, match, participant, candidate):
    if sum(m.queue == match.queue for m in snapshot.new_matches) != 1:
        return False
    before = snapshot.previous_ranks[match.queue]
    after = snapshot.current_ranks[match.queue]
    if any(value is None for value in (before.wins, before.losses, after.wins, after.losses)):
        return False
    wins = after.wins - before.wins
    losses = after.losses - before.losses
    if wins < 0 or losses < 0 or wins + losses != 1:
        return False
    if isinstance(participant, LolParticipant):
        won = participant.win
        if (wins, losses) != ((1, 0) if won else (0, 1)):
            return False
    elif isinstance(participant, Participant) and participant.placement in range(1, 9):
        won = participant.placement <= 4
    else:
        return False
    return (
        (candidate > 0 and won)
        or (candidate < 0 and not won)
        or (candidate == 0 and snapshot.rank_read_after_history)
    )


class TftMatchSummarizer:
    def summarize(self, link, participant, delta):
        if not isinstance(participant, Participant) or participant.placement is None:
            return None
        traits = tuple(sorted(participant.traits, key=lambda t: (-t.tier, -t.units, t.name)))
        return MatchResult(
            link,
            participant.placement,
            participant.level,
            traits,
            tuple(unit for unit in participant.units if unit.stars == 3),
            delta,
        )

    def __init__(self, catalog: TftUnitCatalog | None = None):
        self.catalog = catalog
        self.warning = WarningLimiter(logger)

    def special_events(self, snapshot, queues):
        return (), None

    async def enrich(self, batch, diffs, queues):
        streaks = {}
        updates = list(batch.snapshot_updates)
        events = {}
        for snapshot in diffs:
            streak = snapshot.link.first_streak
            for match in reversed(snapshot.new_matches):
                if match.queue not in queues:
                    continue
                participant = next(
                    (p for p in match.participants if p.puuid == snapshot.link.puuid), None
                )
                if not isinstance(participant, Participant):
                    continue
                if participant.placement is not None:
                    streak = streak + 1 if participant.placement == 1 else 0
                    streaks[(snapshot.link, match.id)] = streak
                candidates = []
                if self.catalog is not None:
                    for unit in participant.units:
                        if unit.stars != 3:
                            continue
                        try:
                            cost = await self.catalog.cost_for(unit.api_name)
                        except Exception:
                            self.warning.warn("Catálogo de unidades do TFT indisponível")
                            continue
                        if type(cost) is int and cost >= 4:
                            candidates.append((cost, unit.api_name, unit))
                if candidates:
                    cost, _, unit = min(candidates, key=lambda item: (-item[0], item[1]))
                    events[(snapshot.link.guild_id, snapshot.link.user_id, match.id)] = (
                        TftThreeStarEvent(snapshot.link, match.id, unit, cost)
                    )
            updates.append((snapshot.link, SnapshotUpdate(first_streak=streak)))
        matches = tuple(
            replace(
                match,
                results=tuple(
                    replace(result, first_streak=streaks.get((result.link, match.match_id), 0))
                    for result in match.results
                ),
            )
            for match in batch.matches
        )
        return replace(
            batch,
            matches=matches,
            snapshot_updates=tuple(updates),
            tft_events=tuple(events.values()),
        )


class LolMatchSummarizer:
    def __init__(self, *, clock=time.time):
        self.clock = clock

    async def enrich(self, batch, diffs, queues):
        return batch

    def summarize(self, link, participant, delta):
        if not isinstance(participant, LolParticipant):
            return None
        return LolMatchResult(link, participant, delta)

    def special_events(self, snapshot, queues):
        events = []
        streak = snapshot.link.loss_streak
        for match in reversed(snapshot.new_matches):
            ranked = match.queue in queues
            participant = next(
                (p for p in match.participants if p.puuid == snapshot.link.puuid), None
            )
            if not isinstance(participant, LolParticipant):
                continue
            recent = (
                match.ended_at_ms is not None
                and 0 <= self.clock() * 1000 - match.ended_at_ms <= 12 * 60 * 60 * 1000
            )
            eligible = ranked or (play_queue(match.queue_id) and recent)
            for kind, count in (
                ("pentakill", participant.pentakills),
                ("quadrakill", participant.quadrakills),
            ):
                if eligible and count > 0:
                    events.append(
                        LolSpecialEvent(
                            snapshot.link,
                            match.id,
                            kind,
                            count,
                            match.queue_id,
                            match.game_mode,
                            participant.champion or None,
                            participant.duration,
                            match.ended_at_ms,
                        )
                    )
            # A sequência e a zoeira medem apenas o desempenho competitivo ranqueado.
            if not ranked:
                continue
            streak = 0 if participant.win else streak + 1
            if snapshot.link.zoeira:
                if participant.deaths >= 10 and participant.kills == 0:
                    events.append(
                        LolSpecialEvent(snapshot.link, match.id, "zero_kills", participant.deaths)
                    )
                if not participant.win and streak >= 3:
                    events.append(LolSpecialEvent(snapshot.link, match.id, "loss_streak", streak))
        return tuple(events), SnapshotUpdate(streak)


class SnapshotEventEngine:
    """Build one batch for a game from already fetched snapshot differences."""

    def __init__(self, game, queues, summarizer: MatchSummarizer):
        self.game = game
        self.queues = frozenset(queues)
        self.summarizer = summarizer

    async def enrich(self, batch, diffs):
        matching = tuple(diff for diff in diffs if diff.link.game == self.game)
        return await self.summarizer.enrich(batch, matching, self.queues)

    def diff(self, snapshots: tuple[SnapshotDiff, ...]) -> EventBatch:
        promotions = []
        grouped = defaultdict(list)
        match_details = {}
        special_events = []
        updates = []
        for snapshot in snapshots:
            if snapshot.link.game != self.game:
                continue
            events, update = self.summarizer.special_events(snapshot, self.queues)
            special_events.extend(events)
            if update is not None:
                updates.append((snapshot.link, update))
            for queue in self.queues:
                before = snapshot.previous_ranks.get(queue)
                after = snapshot.current_ranks.get(queue)
                if before is None or after is None or type(before) is not type(after):
                    continue
                # Points alone are not a promotion.
                if isinstance(before, Rank) and isinstance(after, Rank):
                    promoted = after.sort_key[:2] > before.sort_key[:2]
                    highlighted = after.tier in (Tier.MASTER, Tier.GRANDMASTER, Tier.CHALLENGER)
                elif isinstance(before, RatedRank) and isinstance(after, RatedRank):
                    promoted = after.sort_key[0] > before.sort_key[0]
                    highlighted = False
                else:
                    continue
                if promoted:
                    promotions.append(Promotion(snapshot.link, queue, before, after, highlighted))
            for match in snapshot.new_matches:
                if match.queue not in self.queues:
                    continue
                participant = next(
                    (p for p in match.participants if p.puuid == snapshot.link.puuid), None
                )
                delta = None
                before = snapshot.previous_ranks.get(match.queue)
                after = snapshot.current_ranks.get(match.queue)
                if (
                    snapshot.new_match_counts is not None
                    and snapshot.new_match_counts.get(match.queue) == 1
                    and isinstance(before, Rank)
                    and isinstance(after, Rank)
                    and before.points is not None
                    and after.points is not None
                    and before.tier == after.tier
                    and before.division == after.division
                ):
                    candidate = after.points - before.points
                    if attributable_points(snapshot, match, participant, candidate):
                        delta = candidate
                result = self.summarizer.summarize(snapshot.link, participant, delta)
                if result is None:
                    continue
                grouped[(snapshot.link.guild_id, match.queue, match.id)].append(result)
                match_details[(snapshot.link.guild_id, match.queue, match.id)] = match
        matches = tuple(
            RankedMatchEvent(
                self.game,
                guild,
                queue,
                match_id,
                tuple(results),
                match_details[(guild, queue, match_id)].queue_id,
                match_details[(guild, queue, match_id)].game_mode,
                match_details[(guild, queue, match_id)].ended_at_ms,
                match_details[(guild, queue, match_id)].duration,
            )
            for (guild, queue, match_id), results in grouped.items()
        )
        return EventBatch(
            tuple(promotions),
            matches,
            lol_events=tuple(special_events),
            snapshot_updates=tuple(updates),
        )
