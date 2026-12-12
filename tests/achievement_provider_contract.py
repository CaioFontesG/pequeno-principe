from datetime import datetime

from pequeno_principe.domain.achievements import (
    GameProgress,
    PlayerAccount,
    PlayerProfile,
    UnlockedAchievement,
)


async def assert_achievement_provider_contract(provider, *, name, player_id, title_id):
    account = await provider.resolve(name)
    assert isinstance(account, PlayerAccount)
    assert isinstance(account.platform, str) and isinstance(account.player_id, str)
    assert isinstance(account.name, str)
    profile = await provider.profile(player_id)
    assert isinstance(profile, PlayerProfile) and isinstance(profile.player_id, str)
    assert isinstance(profile.name, str) and (profile.score is None or profile.score >= 0)
    games = await provider.recent_games(player_id)
    assert isinstance(games, list)
    for game in games:
        assert isinstance(game, GameProgress) and isinstance(game.title_id, str)
        assert game.unlocked >= 0 and (game.total is None or game.total >= 0)
        assert game.score is None or game.score >= 0
        assert game.total_score is None or game.total_score >= 0
        assert game.last_played is None or (
            isinstance(game.last_played, datetime) and game.last_played.utcoffset() is not None
        )
    achievements = await provider.achievements(player_id, title_id)
    assert isinstance(achievements, list)
    for achievement in achievements:
        assert isinstance(achievement, UnlockedAchievement)
        assert isinstance(achievement.id, str) and isinstance(achievement.title_id, str)
        assert achievement.points is None or achievement.points >= 0
        assert achievement.rarity_percentage is None or 0 <= achievement.rarity_percentage <= 100
        assert achievement.unlocked_at is None or achievement.unlocked_at.utcoffset() is not None


async def assert_presence_provider_contract(provider, player_ids):
    result = await provider.presences(player_ids)
    assert isinstance(result, dict) and set(result) == set(player_ids)
    assert all(
        isinstance(key, str) and (value is None or isinstance(value, str))
        for key, value in result.items()
    )
