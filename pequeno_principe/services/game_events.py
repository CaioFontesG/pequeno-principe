from collections import defaultdict

from pequeno_principe.domain.game_events import (
    EventBatch,
    MatchResult,
    Promotion,
    RankedMatchEvent,
    SnapshotDiff,
)
from pequeno_principe.domain.game_stats import Participant, Rank, RatedRank, Tier


class SnapshotEventEngine:
    """Build one batch for a game from already fetched snapshot differences."""

    def __init__(self, game, queues):
        self.game = game
        self.queues = frozenset(queues)

    def diff(self, snapshots: tuple[SnapshotDiff, ...]) -> EventBatch:
        promotions = []
        grouped = defaultdict(list)
        for snapshot in snapshots:
            if snapshot.link.game != self.game:
                continue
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
                if not isinstance(participant, Participant) or participant.placement is None:
                    continue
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
                traits = tuple(
                    sorted(participant.traits, key=lambda t: (-t.tier, -t.units, t.name))
                )
                grouped[(snapshot.link.guild_id, match.queue, match.id)].append(
                    MatchResult(
                        snapshot.link,
                        participant.placement,
                        participant.level,
                        traits,
                        tuple(unit for unit in participant.units if unit.stars == 3),
                        delta,
                    )
                )
        matches = tuple(
            RankedMatchEvent(self.game, guild, queue, match_id, tuple(results))
            for (guild, queue, match_id), results in grouped.items()
        )
        return EventBatch(tuple(promotions), matches)
