import asyncio
import re
from types import SimpleNamespace

import discord
import pytest

from pequeno_principe.bot.guide_content import AREAS, EXAMPLES, build_guide
from pequeno_principe.config import Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.guide import GuideEmbed, GuideError, find_info_category, paginate
from pequeno_principe.infra.database import Database
from pequeno_principe.infra.guide_discord import (
    BOT,
    CATEGORY_TIP,
    CHANNEL_NAME,
    EVERYONE,
    DiscordGuideTransport,
    check_permissions,
)
from pequeno_principe.infra.guide_repository import SQLiteGuideRepository
from pequeno_principe.services.guide import GuideService


def test_category_and_pagination():
    cats = [SimpleNamespace(name="ℹ️ Info"), SimpleNamespace(name="✨ ÍNFÓ ✨")]
    assert find_info_category(cats) is cats[1]
    assert find_info_category(cats[:1]) is cats[0]
    assert find_info_category([SimpleNamespace(name="informação")]) is None
    lines = [f"{n}:" + "x" * 300 for n in range(90)]
    pages = paginate([("Título", lines)])
    assert [line for page in pages for e in page for line in e.description.split("\n")] == lines
    assert all(len(page) <= 10 and sum(e.size for e in page) <= 6000 for page in pages)
    assert all(len(e.title) <= 256 and len(e.description) <= 4096 for p in pages for e in p)
    with pytest.raises(ValueError):
        paginate([("x", ["x" * 4097])])


def test_permissions():
    with pytest.raises(GuideError, match="Criar tópicos públicos"):
        check_permissions(discord.Permissions.none(), ["create_public_threads"])


class FakeChannel:
    def __init__(self, guild, category):
        self.id, self.name = 123, CHANNEL_NAME
        self.guild, self.category = guild, category
        self.overwrites = {
            target: discord.PermissionOverwrite(**values)
            for target, values in category.overwrites.items()
        }
        self.calls = []
        self.applied = {}
        self.fail = False

    def overwrites_for(self, target):
        current = self.overwrites.get(target, discord.PermissionOverwrite())
        return discord.PermissionOverwrite.from_pair(*current.pair())

    def permissions_for(self, member):
        return self.guild.context

    async def set_permissions(self, target, *, overwrite):
        self.calls.append(target)
        if self.fail:
            self.fail = False
            raise RuntimeError("falha")
        self.applied[target] = overwrite

    async def send(self, **kwargs):
        return SimpleNamespace(id=42)


class FakeGuild:
    def __init__(self):
        self.id = 10
        self.default_role = object()
        self.me = type(
            "Member", (), {"guild_permissions": discord.Permissions.all(), "roles": []}
        )()
        self.context = discord.Permissions(**BOT, manage_channels=True, manage_roles=True)
        self.category = SimpleNamespace(
            id=11,
            name="info",
            text_channels=[],
            overwrites={
                self.default_role: {"send_messages": False, "create_public_threads": False},
                self.me: {"attach_files": True},
            },
        )
        self.category.permissions_for = lambda member: self.context
        self.category.overwrites_for = lambda target: discord.PermissionOverwrite(
            **self.category.overwrites.get(target, {})
        )
        self.categories = [self.category]
        self.created = []

    def get_channel(self, channel_id):
        return None

    async def create_text_channel(self, name, **kwargs):
        assert kwargs == {"category": self.category}
        channel = FakeChannel(self, self.category)
        self.created.append(channel)
        return channel


async def test_discord_guide_creation_and_retry(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = FakeGuild()
    transport = DiscordGuideTransport(guild, lambda description, title: None)
    assert await transport.channel(None) == 123
    channel = guild.created[0]
    assert channel.calls == [guild.me, guild.default_role]
    assert channel.overwrites_for(guild.me).attach_files is True
    assert channel.overwrites_for(guild.me).send_messages is None
    assert channel.applied[guild.me].send_messages is True
    assert await transport.send(123, [GuideEmbed("a", "b")]) == 42
    assert await transport.channel(None) == 123
    assert len(guild.created) == 1


async def test_discord_guide_existing_and_repair(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = FakeGuild()
    guild.context = discord.Permissions(**{name: True for name in BOT}, manage_roles=True)
    guild.me.guild_permissions.manage_channels = False
    channel = FakeChannel(guild, guild.category)
    channel.overwrites = {
        guild.me: discord.PermissionOverwrite(**BOT),
        guild.default_role: discord.PermissionOverwrite(**EVERYONE),
    }
    guild.category.text_channels.append(channel)
    transport = DiscordGuideTransport(guild, lambda description, title: None)
    assert await transport.channel(None) == 123
    assert not channel.calls and not guild.created
    channel.overwrites[guild.me].send_messages = False
    channel.overwrites[guild.default_role].send_messages = True
    assert await transport.channel(None) == 123
    assert channel.calls == [guild.me, guild.default_role]


async def test_discord_guide_missing_role_permissions(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = FakeGuild()
    guild.me.guild_permissions.manage_roles = False
    guild.me.guild_permissions.create_public_threads = False
    with pytest.raises(GuideError) as error:
        await DiscordGuideTransport(guild, None).channel(None)
    assert "Gerenciar cargos" in str(error.value)
    assert "Criar tópicos públicos" in str(error.value)
    assert not guild.created


async def test_discord_guide_reuses_after_failure(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = FakeGuild()
    original = guild.create_text_channel

    async def create(*args, **kwargs):
        channel = await original(*args, **kwargs)
        channel.fail = True
        return channel

    guild.create_text_channel = create
    transport = DiscordGuideTransport(guild, None)
    with pytest.raises(RuntimeError):
        await transport.channel(None)
    assert await transport.channel(None) == 123
    assert len(guild.created) == 1


@pytest.mark.parametrize("existing", [False, True])
async def test_read_only_category_stops_before_changes(monkeypatch, existing):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = FakeGuild()
    guild.context.send_messages = False
    channel = FakeChannel(guild, guild.category)
    if existing:
        guild.category.text_channels.append(channel)
    with pytest.raises(GuideError, match=re.escape(CATEGORY_TIP)):
        await DiscordGuideTransport(guild, None).channel(None)
    assert not guild.created and not channel.calls


@pytest.mark.parametrize("manage_roles", [False, True])
@pytest.mark.parametrize("existing", [False, True])
async def test_bot_role_category_permissions_allow_publication(monkeypatch, manage_roles, existing):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = FakeGuild()
    role = object()
    guild.me.roles = [role]
    guild.category.overwrites[role] = {"manage_roles": manage_roles}
    if manage_roles:
        guild.context.send_messages = False
    if existing:
        guild.category.text_channels.append(FakeChannel(guild, guild.category))
    assert await DiscordGuideTransport(guild, None).channel(None) == 123


async def test_permission_failure_has_category_tip_and_extra_names(monkeypatch):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = FakeGuild()
    channel = FakeChannel(guild, guild.category)
    channel.overwrites[guild.me] = discord.PermissionOverwrite(**BOT)
    channel.overwrites[guild.default_role].create_public_threads = None
    guild.category.text_channels.append(channel)
    calls = []

    async def fail(target, *, overwrite):
        calls.append(target)
        raise forbidden()

    channel.set_permissions = fail
    with pytest.raises(GuideError) as error:
        await DiscordGuideTransport(guild, None).channel(None)
    assert len(calls) == 3
    assert "configurar permissões de @everyone (código 50013)" in str(error.value)
    assert CATEGORY_TIP in str(error.value)
    assert "Libere também: " in str(error.value)
    assert "Criar tópicos públicos" in str(error.value)


def forbidden(code=50013):
    response = SimpleNamespace(status=403, reason="Forbidden")
    return discord.Forbidden(response, {"code": code, "message": "Forbidden"})


class StrictGuild(FakeGuild):
    def __init__(self):
        super().__init__()
        self.me.guild_permissions = discord.Permissions(
            **{name: True for name in {*BOT, *EVERYONE, "manage_roles", "manage_channels"}}
        )
        self.category.overwrites[self.me]["attach_files"] = True
        self.category.overwrites[self.default_role]["manage_messages"] = False

    async def create_text_channel(self, name, **kwargs):
        if "overwrites" not in kwargs:
            raise forbidden()
        channel = FakeChannel(self, self.category)
        channel.overwrites = kwargs["overwrites"]
        self.created.append(channel)
        return channel


async def test_discord_guide_fallback_creation(monkeypatch, caplog):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = StrictGuild()
    guild.context.update(**BOT)
    transport = DiscordGuideTransport(guild, lambda description, title: None)
    assert await transport.channel(None) == 123
    assert await transport.send(123, [GuideEmbed("a", "b")]) == 42
    assert "criar canal sincronizado" in caplog.text and "50013" in caplog.text
    assert not guild.created[0].calls


async def test_discord_guide_filters_overwrites(monkeypatch, caplog):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = StrictGuild()
    guild.context.update(**BOT)
    channel = FakeChannel(guild, guild.category)
    guild.category.text_channels.append(channel)
    original = channel.set_permissions

    async def strict_set(target, *, overwrite):
        if any(
            value is not None and not getattr(guild.me.guild_permissions, name)
            for name, value in overwrite
        ):
            raise forbidden()
        await original(target, overwrite=overwrite)

    channel.set_permissions = strict_set
    transport = DiscordGuideTransport(guild, None)
    assert await transport.channel(None) == 123
    assert channel.calls == [guild.me, guild.default_role]
    assert channel.applied[guild.me].send_messages is True
    assert channel.applied[guild.default_role].send_messages is False
    assert "attach_files" in caplog.text and "manage_messages" in caplog.text
    channel.overwrites.update(channel.applied)  # CHANNEL_UPDATE refreshes the cache later.
    assert await transport.channel(None) == 123
    assert len(channel.calls) == 2


@pytest.mark.parametrize("code", [50013, 60003])
async def test_discord_guide_failure_reports_stage(monkeypatch, caplog, code):
    monkeypatch.setattr(discord, "TextChannel", FakeChannel)
    guild = StrictGuild()

    async def fail(*args, **kwargs):
        raise forbidden(code)

    guild.create_text_channel = fail
    with pytest.raises(GuideError) as error:
        await DiscordGuideTransport(guild, None).channel(None)
    assert str(code) in str(error.value) and "criar canal" in str(error.value)
    assert str(code) in caplog.text and "criar canal" in caplog.text
    if code == 60003:
        assert "2FA" in str(error.value)


class Transport:
    def __init__(self):
        self.channel_id = 1
        self.data = {}
        self.next_id = 0
        self.fail = False
        self.fail_send_at = None

    async def channel(self, saved_id):
        return self.channel_id

    async def exists(self, channel_id, message_id):
        if self.fail:
            raise RuntimeError("transitório")
        return (channel_id, message_id) in self.data

    async def edit(self, channel_id, message_id, embeds):
        self.data[channel_id, message_id] = embeds

    async def send(self, channel_id, embeds):
        if self.fail_send_at == self.next_id + 1:
            raise RuntimeError("falha no envio")
        self.next_id += 1
        self.data[channel_id, self.next_id] = embeds
        return self.next_id

    async def delete(self, channel_id, message_id):
        self.data.pop((channel_id, message_id), None)


async def test_publishing_and_repository(tmp_path):
    db = Database(tmp_path / "guide.db")
    await db.open()
    try:
        await db.migrate()
        await db.migrate()
        repo = SQLiteGuideRepository(db)
        service = GuideService(repo)
        transport = Transport()
        pages = [[GuideEmbed("a", str(i))] for i in range(3)]
        await asyncio.gather(*(service.publish(1, transport, pages) for _ in range(2)))
        assert await repo.messages(1) == [1, 2, 3]
        assert len(transport.data) == 3
        transport.data.pop((1, 2))
        await service.publish(1, transport, pages)
        assert await repo.messages(1) == [1, 4, 5]
        assert sorted(transport.data) == [(1, 1), (1, 4), (1, 5)]
        await service.publish(1, transport, pages[:1])
        assert await repo.messages(1) == [1]
        await service.publish(1, transport, pages)
        assert await repo.messages(1) == [1, 6, 7]
        transport.fail = True
        with pytest.raises(RuntimeError):
            await service.publish(1, transport, pages)
        assert await repo.messages(1) == [1, 6, 7]
        transport.fail = False
        transport.channel_id = 2
        await service.publish(1, transport, pages)
        assert await repo.channel(1) == 2
        assert await repo.messages(1) == [8, 9, 10]
        assert await repo.channel(2) is None
        transport.channel_id = 3
        transport.fail_send_at = 12
        with pytest.raises(RuntimeError):
            await service.publish(1, transport, pages)
        assert await repo.messages(1) == [11]
        transport.fail_send_at = None
        await service.publish(1, transport, pages)
        assert await repo.messages(1) == [11, 12, 13]
    finally:
        await db.close()


async def test_real_tree(tmp_path, monkeypatch):
    monkeypatch.setenv("DISCORD_TOKEN", "test")
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "bot.db"))
    bot = Container(Settings.from_env(load_file=False)).create_bot()
    try:
        await bot.setup_hook()
        pages = build_guide(bot.tree)
        commands = [c for c in bot.tree.walk_commands() if not hasattr(c, "commands")]
        assert {c.qualified_name for c in commands} == set(EXAMPLES)
        for command in commands:
            names = {p.name for p in command.parameters}
            required = {p.name for p in command.parameters if p.required}
            used = set(re.findall(r"(?:^|\s)([a-z][a-z0-9_]*):", EXAMPLES[command.qualified_name]))
            assert required <= used <= names
        assert all(
            any(c.qualified_name.split()[0] in roots.split() for roots in AREAS.values())
            for c in commands
        )
        assert all(len(p) <= 10 and sum(e.size for e in p) <= 6000 for p in pages)
        assert all(len(e.description) <= 4096 for p in pages for e in p)
        text = "\n".join(e.description for p in pages for e in p)
        assert all(f"**{c.qualified_name}**" in text for c in commands)
    finally:
        await bot.close()
