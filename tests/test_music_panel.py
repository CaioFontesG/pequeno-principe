import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import pytest

from pequeno_principe.bot.music_panel import PanelController, PanelView, progress_bar, render_panel
from pequeno_principe.domain.music_queue import LoopMode, Track
from pequeno_principe.services.music_player import PlayerSnapshot


def snapshot(track, *, paused=False):
    return PlayerSnapshot(track, 30, 60, (), LoopMode.OFF, 50, paused, False)


def test_render_limits_and_progress():
    track = Track(
        "*" * 10000,
        "https://example.com",
        123,
        artist="a" * 10000,
        thumbnail="https://example.com/image",
    )
    panel = render_panel(snapshot(track))
    assert len(panel) < 6000
    assert panel.image.url == track.thumbnail
    assert "0:30 / 1:00" in panel.description
    assert progress_bar(-5, 60).startswith("●")
    assert progress_bar(90, 60).endswith("●")
    assert len(progress_bar(5, None)) == 12


class Repository:
    def __init__(self):
        self.rows = {}

    async def save(self, guild, channel, message):
        self.rows[guild] = (channel, message)

    async def delete(self, guild):
        self.rows.pop(guild, None)


class Message:
    def __init__(self, channel, ident):
        self.channel, self.id, self.deleted, self.view = channel, ident, False, None
        self.missing = False

    async def edit(self, **kwargs):
        if self.missing:
            raise discord.NotFound(SimpleNamespace(status=404, reason="gone"), "gone")
        self.view = kwargs.get("view")

    async def delete(self):
        self.deleted = True


class Channel:
    id = 42

    def __init__(self):
        self.messages = []

    async def send(self, **kwargs):
        await asyncio.sleep(0)
        message = Message(self, len(self.messages) + 1)
        message.view = kwargs.get("view")
        self.messages.append(message)
        return message


@pytest.mark.asyncio
async def test_panel_serializes_changes_and_disables_at_end():
    first, second = (
        Track("First", "https://example.com", 1),
        Track("Second", "https://example.com", 1),
    )
    channel, repo = Channel(), Repository()
    state = SimpleNamespace(value=snapshot(first))

    async def get_snapshot(guild):
        return state.value

    music = SimpleNamespace(player=SimpleNamespace(snapshot=get_snapshot), channels={1: channel})
    panel = PanelController(music, repo)
    await panel.refresh(1)
    state.value = snapshot(second)
    await asyncio.gather(*(panel.refresh(1) for _ in range(8)))
    assert len(channel.messages) == 2
    assert channel.messages[0].deleted
    assert repo.rows[1] == (42, 2)
    state.value = snapshot(None)
    await panel.refresh(1)
    assert channel.messages[-1].view is None
    assert 1 not in panel.timers
    state.value = None
    await panel.refresh(1)
    assert channel.messages[-1].view is None
    await panel.close()


@pytest.mark.asyncio
async def test_missing_message_stops_timer():
    channel, repo = Channel(), Repository()
    track = Track("First", "https://example.com", 1)

    async def get_snapshot(guild):
        return snapshot(track)

    panel = PanelController(
        SimpleNamespace(player=SimpleNamespace(snapshot=get_snapshot), channels={1: channel}), repo
    )
    await panel.refresh(1)
    channel.messages[0].missing = True
    await panel.refresh(1)
    assert not panel.messages and not repo.rows and not panel.timers
    await panel.close()


async def test_forget_clears_controller_state():
    channel, repo = Channel(), Repository()
    track = Track("First", "https://example.com", 1)
    music = SimpleNamespace(
        player=SimpleNamespace(snapshot=lambda _: asyncio.sleep(0, result=snapshot(track))),
        channels={1: channel},
    )
    panel = PanelController(music, repo)
    await panel.refresh(1)
    panel.request(1)
    await panel.forget(1)
    assert all(
        1 not in mapping
        for mapping in (
            panel.messages,
            panel.tracks,
            panel.locks,
            panel.updates,
            panel.timers,
            repo.rows,
        )
    )
    await panel.close()


async def test_restore_removes_inaccessible_records_and_continues():
    repo = Repository()
    repo.rows = {1: (1, 1), 2: (2, 2)}

    async def all_rows():
        return [(guild, *row) for guild, row in repo.rows.items()]

    repo.all = all_rows

    async def fetch(channel_id):
        if channel_id == 1:
            raise discord.NotFound(SimpleNamespace(status=404, reason="gone"), "gone")
        raise RuntimeError("temporary")

    bot = SimpleNamespace(get_channel=lambda _: None, fetch_channel=fetch)
    panel = PanelController(SimpleNamespace(bot=bot), repo)
    await panel.restore()
    assert list(repo.rows) == [2]


async def test_panel_click_defers_and_refreshes_without_followup():
    track = Track("First", "https://example.com", 1)
    channel = object()
    message = SimpleNamespace(id=10)
    player = SimpleNamespace(snapshot=AsyncMock(return_value=snapshot(track)), skip=AsyncMock())
    controller = SimpleNamespace(messages={1: message}, refresh=AsyncMock())
    music = SimpleNamespace(player=player, panel=controller)
    interaction = SimpleNamespace(
        guild_id=1,
        guild=SimpleNamespace(voice_client=SimpleNamespace(channel=channel)),
        user=SimpleNamespace(voice=SimpleNamespace(channel=channel)),
        message=message,
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
    )
    await PanelView(music).callback_for("skip")(interaction)
    interaction.response.defer.assert_awaited_once_with()
    interaction.followup.send.assert_not_awaited()
    controller.refresh.assert_awaited_once_with(1)
