import time
from collections import defaultdict

from pequeno_principe.domain.game_events import (
    EventBatch,
    LolMatchResult,
    LolSpecialEvent,
    MatchResult,
    Promotion,
    RankedMatchEvent,
    SnapshotDiff,
    SnapshotUpdate,
)
from pequeno_principe.domain.game_stats import LolParticipant, Participant, Rank, RatedRank, Tier
from pequeno_principe.domain.lol_queues import play_queue
from pequeno_principe.ports.game_events import MatchSummarizer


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

    def special_events(self, snapshot, queues):
        return (), None


class LolMatchSummarizer:
    def __init__(self, *, clock=time.time):
        self.clock = clock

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

    def diff(self, snapshots: tuple[SnapshotDiff, ...]) -> EventBatch:
        promotions = []
        grouped = defaultdict(list)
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
                    and before.tier == after.tier
                    and before.division == after.division
                ):
                    delta = after.points - before.points
                result = self.summarizer.summarize(snapshot.link, participant, delta)
                if result is None:
                    continue
                grouped[(snapshot.link.guild_id, match.queue, match.id)].append(result)
        matches = tuple(
            RankedMatchEvent(self.game, guild, queue, match_id, tuple(results))
            for (guild, queue, match_id), results in grouped.items()
        )
        return EventBatch(
            tuple(promotions),
            matches,
            lol_events=tuple(special_events),
            snapshot_updates=tuple(updates),
        )
