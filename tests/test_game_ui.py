import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from pequeno_principe.bot.features.duel_games import DuelGameCommands
from pequeno_principe.bot.features.trivia import Trivia, TriviaView
from pequeno_principe.domain.trivia import Question, TriviaGame
from pequeno_principe.infra.word_lists import load_words
from pequeno_principe.services.channel_games import ChannelGames


async def test_challenge_pings_only_target_and_fetches_channel_message():
    member = SimpleNamespace(id=2, bot=False, mention="<@2>")
    message = object()
    interaction = SimpleNamespace(
        user=SimpleNamespace(id=1),
        guild_id=3,
        response=SimpleNamespace(send_message=AsyncMock()),
        original_response=AsyncMock(return_value=SimpleNamespace(id=4)),
        channel=SimpleNamespace(fetch_message=AsyncMock(return_value=message)),
    )
    cog = DuelGameCommands(None, SimpleNamespace(duel_games=SimpleNamespace(validate=Mock())))
    await cog.challenge(interaction, member, 0, False)
    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["content"] == "<@2>"
    assert kwargs["allowed_mentions"].to_dict() == {
        "parse": [],
        "users": [2],
    }
    assert kwargs["view"].message is message
    interaction.channel.fetch_message.assert_awaited_once_with(4)
    kwargs["view"].stop()


async def test_trivia_uses_injected_random_and_cleans_up_cancelled_task():
    game = TriviaGame(Question(1, None, None, "P", ("A", "B", "C", "D")))
    games = ChannelGames()
    assert games.start(1, 2, game, 65)
    random = SimpleNamespace(choice=lambda values: values[-1])
    service = SimpleNamespace(games=games)
    view = TriviaView(service, 1, 2, game, random)
    assert [button.label for button in view.children] == ["D", "C", "B", "A"]
    cog = Trivia(None, SimpleNamespace(trivia=service, random=random))
    task = asyncio.create_task(cog.end_round(view))
    cog.tasks.add(task)
    task.add_done_callback(cog.tasks.discard)
    await asyncio.sleep(0)
    await cog.cog_unload()
    await asyncio.gather(task, return_exceptions=True)
    await asyncio.sleep(0)
    assert not cog.tasks
    assert games.get(1, 2) is None
    assert game.finished


def test_word_list_has_common_five_letter_words():
    words = load_words()["termo"]
    assert len(set(words)) >= 400
    assert not {"balir", "betão", "bilha", "botim", "biela"} & set(words)
