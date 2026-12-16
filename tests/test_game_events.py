from pequeno_principe.domain.game_events import SnapshotDiff
from pequeno_principe.domain.game_stats import (
    GameLink,
    Match,
    Participant,
    Queue,
    Rank,
    RatedRank,
    RatedTier,
    Tier,
    Trait,
    Unit,
)
from pequeno_principe.services.game_events import SnapshotEventEngine, TftMatchSummarizer


def test_promotions_and_falls():
    link = GameLink(1, 1, "tft", "a", "b", "p")
    queue = Queue.RANKED_TFT
    turbo = Queue.RANKED_TFT_TURBO
    engine = SnapshotEventEngine("tft", [queue, turbo], TftMatchSummarizer())
    old = {queue: Rank(Tier.DIAMOND, "I", 90), turbo: RatedRank(RatedTier.BLUE, 3000)}
    new = {queue: Rank(Tier.MASTER, None, 0), turbo: RatedRank(RatedTier.PURPLE, 2900)}
    batch = engine.diff((SnapshotDiff(link, old, new, ()),))
    assert len(batch.promotions) == 2
    assert next(p for p in batch.promotions if p.queue == queue).highlighted
    assert not engine.diff((SnapshotDiff(link, new, old, ()),)).promotions
    same = {queue: Rank(Tier.DIAMOND, "I", 95)}
    assert not engine.diff((SnapshotDiff(link, old, same, ()),)).promotions


def test_shared_match_is_grouped_and_points_are_conservative():
    queue = Queue.RANKED_TFT
    first = GameLink(1, 1, "tft", "a", "b", "p1")
    second = GameLink(1, 2, "tft", "c", "d", "p2")
    other = GameLink(2, 3, "tft", "e", "f", "p2")
    match = Match(
        "m",
        (
            Participant("p1", 1, 9, (Trait("x", 2, 4),), (Unit("u", 3),)),
            Participant("p2", 2, 8),
        ),
        queue,
    )
    old = {queue: Rank(Tier.GOLD, "I", 10, 4, 3)}
    new = {queue: Rank(Tier.GOLD, "I", 30, 5, 3)}
    batch = SnapshotEventEngine("tft", [queue], TftMatchSummarizer()).diff(
        tuple(
            SnapshotDiff(link, old, new, (match,), {queue: count})
            for link, count in ((first, 1), (second, 2), (other, 1))
        )
    )
    assert len(batch.matches) == 2
    result = batch.matches[0].results
    assert len(result) == 2 and result[0].placement == 1
    assert result[0].three_star_units == (Unit("u", 3),)
    assert result[0].points_change == 20 and result[1].points_change is None


def test_unknown_counts_and_other_games_do_not_generate_points_or_events():
    queue = Queue.RANKED_TFT
    link = GameLink(1, 1, "tft", "a", "b", "p")
    match = Match("m", (Participant("p", 1, 9),), queue)
    old = {queue: Rank(Tier.GOLD, "I", 10)}
    new = {queue: Rank(Tier.GOLD, "I", 20)}
    snapshot = SnapshotDiff(link, old, new, (match,))
    assert (
        SnapshotEventEngine("tft", [queue], TftMatchSummarizer())
        .diff((snapshot,))
        .matches[0]
        .results[0]
        .points_change
        is None
    )
    assert not SnapshotEventEngine("other", [queue], TftMatchSummarizer()).diff((snapshot,)).matches
