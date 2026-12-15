from collections.abc import Iterable, Set
from dataclasses import dataclass

from pequeno_principe.domain.achievements import AchievementEvent, AchievementKind, Rarity
from pequeno_principe.domain.game_events import EventBatch, MatchResult, promotion_delivery_key
from pequeno_principe.domain.game_stats import Rank, RatedRank

DAILY_CAP = 300
RULES = {
    "common": 0,
    "uncommon": 0,
    "rare": 20,
    "legendary": 50,
    "completion": 200,
    "milestone": 100,
    "division": 50,
    "tier": 150,
    "pentakill": 100,
    "challenge": 30,
    "win": 30,
}
HIGH_CHALLENGE_LEVELS = frozenset(
    ("PLATINUM", "EMERALD", "DIAMOND", "MASTER", "GRANDMASTER", "CHALLENGER")
)


@dataclass(frozen=True, slots=True)
class RewardClaim:
    guild_id: int
    user_id: int
    source: str
    key: str
    amount: int
    reason: str


def _reason(label: str, game: str) -> str:
    return f"{label} · {game}"[:100]


def claims_for_achievement_events(events: Iterable[AchievementEvent]) -> list[RewardClaim]:
    claims = []
    for event in events:
        if event.player.platform not in ("xbox", "steam"):
            continue
        if event.kind == AchievementKind.ACHIEVEMENT:
            amount = RULES[event.rarity.value]
            label = "Conquista lendária" if event.rarity == Rarity.LEGENDARY else "Conquista rara"
        elif event.kind == AchievementKind.COMPLETION:
            amount, label = RULES["completion"], "100%"
        elif event.kind == AchievementKind.MILESTONE and event.player.platform == "xbox":
            amount, label = RULES["milestone"], "Marco de pontuação"
        else:
            continue
        if amount:
            claims.append(
                RewardClaim(
                    event.player.guild_id,
                    event.player.user_id,
                    event.player.platform,
                    event.key,
                    amount,
                    _reason(label, event.title_name or "Xbox"),
                )
            )
    return claims


def claims_for_game_batch(
    game: str,
    guild_id: int,
    batch: EventBatch,
    year: int,
    *,
    challenge_level_changes: Set[tuple[int, int, str]] = frozenset(),
) -> list[RewardClaim]:
    """Build claims; challenge level changes must be supplied by the collector.

    EventBatch alone cannot distinguish a level change from a title-only announcement.
    The set contains (user_id, challenge_id, level) for confirmed level increases.
    """
    if game not in ("lol", "tft"):
        return []
    claims = []
    display = "LoL" if game == "lol" else "TFT"
    for promotion in batch.promotions:
        link, before, after = promotion.link, promotion.before, promotion.after
        if link.guild_id != guild_id or link.game != game or type(before) is not type(after):
            continue
        if isinstance(before, Rank) and isinstance(after, Rank):
            if after.sort_key[:2] <= before.sort_key[:2]:
                continue
        elif isinstance(before, RatedRank) and isinstance(after, RatedRank):
            if after.sort_key[0] <= before.sort_key[0]:
                continue
        else:
            continue
        tier = before.tier != after.tier
        claims.append(
            RewardClaim(
                guild_id,
                link.user_id,
                game,
                f"{promotion_delivery_key(promotion)}:{year}",
                RULES["tier" if tier else "division"],
                _reason("Subida de tier" if tier else "Subida de divisão", display),
            )
        )
    if game == "lol":
        for event in batch.lol_events:
            if (
                event.link.guild_id == guild_id
                and event.link.game == game
                and event.kind == "pentakill"
                and event.value > 0
            ):
                claims.append(
                    RewardClaim(
                        guild_id,
                        event.link.user_id,
                        game,
                        f"penta:{event.match_id}",
                        RULES["pentakill"] * event.value,
                        _reason("Pentakill", display),
                    )
                )
        for link, achievements in batch.achievements:
            if link.guild_id != guild_id or link.game != game:
                continue
            for achievement in achievements:
                if (
                    achievement.level in HIGH_CHALLENGE_LEVELS
                    and (link.user_id, achievement.id, achievement.level) in challenge_level_changes
                ):
                    claims.append(
                        RewardClaim(
                            guild_id,
                            link.user_id,
                            game,
                            f"challenge:{achievement.id}:{achievement.level}",
                            RULES["challenge"],
                            _reason("Desafio", display),
                        )
                    )
    else:
        for match in batch.matches:
            if match.guild_id != guild_id or match.game != game:
                continue
            for result in match.results:
                if (
                    isinstance(result, MatchResult)
                    and result.link.guild_id == guild_id
                    and result.link.game == game
                    and result.placement == 1
                ):
                    claims.append(
                        RewardClaim(
                            guild_id,
                            result.link.user_id,
                            game,
                            f"win:{match.match_id}",
                            RULES["win"],
                            _reason("1º lugar", display),
                        )
                    )
    return claims
