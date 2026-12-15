from datetime import UTC, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from pequeno_principe.bot.game_publisher import DiscordGamePublisher
from pequeno_principe.bot.lol_presenter import LolPresenter
from pequeno_principe.bot.tft_presenter import TftPresenter
from pequeno_principe.domain.game_stats import (
    Achievement,
    GameLink,
    LolParticipant,
    Match,
    Participant,
    Queue,
    Rank,
    Tier,
)
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.game_stats import SQLiteGameStats
from pequeno_principe.infra.rewards import SQLiteRewardRepository
from pequeno_principe.services.game_events import (
    LolMatchSummarizer,
    SnapshotEventEngine,
    TftMatchSummarizer,
)
from pequeno_principe.services.game_poller import GamePoller
from pequeno_principe.services.game_rewards import GameRewardPublisher
from pequeno_principe.services.lol_collectors import ChallengeCollector
from pequeno_principe.services.rewards import RewardService


class Source:
    def __init__(self, game):
        self.queue = Queue.RANKED_TFT if game == "tft" else Queue.RANKED_SOLO_5x5
        self.game = game
        self.rank = Rank(Tier.GOLD, "IV", 0)
        self.ids = []
        self.challenges = ()
        self.placement = 1
        self.pentakills = 1

    async def ranks(self, *args):
        return {self.queue: self.rank}

    async def match_ids(self, *args):
        return self.ids

    async def match(self, match_id, *args):
        if self.game == "tft":
            player = Participant("p", self.placement, 8)
        else:
            player = LolParticipant(
                "p", "Ahri", True, 5, 1, 2, 100, 1000, 10, 1200, self.pentakills, 0, 100
            )
        return Match(match_id, (player,), self.queue)

    async def achievements(self, *args):
        return self.challenges


class Channel:
    def __init__(self, rewards):
        self.rewards = rewards
        self.messages = []
        self.balances_at_send = []
        self.fail = False

    async def send(self, *, embed=None, embeds=None, content=None, allowed_mentions, **kwargs):
        self.balances_at_send.append(sum(e.amount for e in await self.rewards.history(1, 2)))
        if self.fail:
            raise RuntimeError("falha de envio")
        self.messages.extend(embeds if embeds is not None else [embed])
        return SimpleNamespace(id=1)


def content(channel):
    return "\n".join(
        (message.description or "") + "\n" + "\n".join(f.value for f in message.fields)
        for message in channel.messages
    )


@pytest.fixture
async def environment(tmp_path):
    database = Database(tmp_path / "games.db")
    await database.open()
    await database.migrate()
    repo = SQLiteGameStats(database)
    clock = SimpleNamespace(value=datetime(2026, 1, 2, 2, 59, tzinfo=UTC))
    clock.now = lambda: clock.value
    rewards = RewardService(SQLiteRewardRepository(database), clock, ZoneInfo("America/Sao_Paulo"))
    channel = Channel(rewards)

    async def make(game, configured=True):
        source = Source(game)
        link = GameLink(1, 2, game, "Player", "BR", "p")
        await repo.save_link(link)
        if configured:
            await repo.set_channel(1, game, 10)
            await repo.set_channel(1, "achievements", 10)
        guild = SimpleNamespace(get_channel=lambda _: channel)
        bot = SimpleNamespace(get_guild=lambda _: guild)

        async def resolve(kind, name):
            return name

        names = SimpleNamespace(resolve=resolve)
        presenter = TftPresenter(names) if game == "tft" else LolPresenter(names)
        publisher = GameRewardPublisher(DiscordGamePublisher(bot, repo, presenter), rewards)
        summarizer = TftMatchSummarizer() if game == "tft" else LolMatchSummarizer()
        collectors = () if game == "tft" else (ChallengeCollector(source),)
        poller = GamePoller(
            game,
            [source.queue],
            source,
            source,
            repo,
            SnapshotEventEngine(game, [source.queue], summarizer),
            publisher,
            collectors=collectors,
        )
        return source, link, poller

    yield SimpleNamespace(make=make, repo=repo, rewards=rewards, clock=clock, channel=channel)
    await database.close()


async def amounts(env):
    return sorted(e.amount for e in await env.rewards.history(1, 2))


@pytest.mark.parametrize("game,expected", [("lol", 100), ("tft", 30)])
async def test_match_baseline_reward_and_reprocessing(environment, game, expected):
    env = environment
    source, _, poller = await env.make(game)
    source.ids = ["old"]
    await poller.cycle()
    assert await amounts(env) == []
    assert not env.channel.messages
    source.ids = ["new", "old"]
    await poller.cycle()
    assert await amounts(env) == [expected]
    assert f"+{expected} {'moedas' if game == 'lol' else '🪙'}" in content(env.channel)
    assert env.channel.balances_at_send[0] == expected
    await poller.cycle()
    assert await amounts(env) == [expected]


@pytest.mark.parametrize("game,expected", [("lol", 100), ("tft", 30)])
async def test_send_failure_retry_and_relink(environment, game, expected):
    env = environment
    source, link, poller = await env.make(game)
    await poller.cycle()
    source.ids = ["match"]
    env.channel.fail = True
    await poller.cycle()
    assert await amounts(env) == [expected]
    assert env.channel.balances_at_send == [expected]
    assert not await env.repo.was_match_processed(link, "match")
    env.channel.fail = False
    await poller.cycle()
    assert await amounts(env) == [expected]
    assert f"+{expected} {'moedas' if game == 'lol' else '🪙'}" in content(env.channel)
    await env.repo.delete_link(1, 2, game)
    await env.repo.save_link(link)
    source.ids = []
    await poller.cycle()
    source.ids = ["match"]
    await poller.cycle()
    assert await amounts(env) == [expected]


@pytest.mark.parametrize("game,expected", [("lol", 100), ("tft", 30)])
async def test_missing_channel_still_credits_and_consumes_event(environment, game, expected):
    env = environment
    source, link, poller = await env.make(game, configured=False)
    await poller.cycle()
    source.ids = ["match"]
    await poller.cycle()
    assert await amounts(env) == [expected]
    assert await env.repo.was_match_processed(link, "match")
    await env.repo.set_channel(1, game, 10)
    await env.repo.set_channel(1, "achievements", 10)
    await poller.cycle()
    assert not env.channel.messages
    assert await amounts(env) == [expected]


@pytest.mark.parametrize("game", ["lol", "tft"])
async def test_promotions_and_brasilia_daily_cap(environment, game):
    env = environment
    source, _, poller = await env.make(game)
    await poller.cycle()
    source.rank = Rank(Tier.GOLD, "III", 0)
    await poller.cycle()
    assert await amounts(env) == [50]
    source.rank = Rank(Tier.PLATINUM, "IV", 0)
    await poller.cycle()
    assert await amounts(env) == [50, 150]
    source.ids = [f"m{i}" for i in range(10)]
    await poller.cycle()
    assert sum(await amounts(env)) == 300
    assert "+150 🪙" in content(env.channel)
    if game == "tft":
        assert "+10 🪙" in content(env.channel)
        assert content(env.channel).count("+10 🪙") == 1
    env.clock.value = datetime(2026, 1, 2, 3, 0, tzinfo=UTC)
    source.ids = ["next", *source.ids]
    await poller.cycle()
    assert sum(await amounts(env)) == 300 + (100 if game == "lol" else 30)


async def test_lol_high_challenge_level_awarded_only_for_level_increase(environment):
    env = environment
    source, _, poller = await env.make("lol")
    source.challenges = (Achievement(1, "Desafio", "GOLD", None),)
    await poller.cycle()
    source.challenges = (Achievement(1, "Desafio", "PLATINUM", None),)
    await poller.cycle()
    assert await amounts(env) == [30]
    assert "+30 🪙" in content(env.channel)
    source.challenges = (Achievement(1, "Desafio", "PLATINUM", "Título"),)
    await poller.cycle()
    assert await amounts(env) == [30]
