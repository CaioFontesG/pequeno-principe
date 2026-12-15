import asyncio
import re
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import discord
import pytest
from discord import app_commands

from pequeno_principe.bot.features.general import help_pages
from pequeno_principe.bot.features.guide import Guide
from pequeno_principe.bot.guide_content import (
    ESSENTIAL,
    build_guide,
    command_text,
    is_admin,
    permission_check,
)
from pequeno_principe.bot.responses import embed
from pequeno_principe.config import Settings
from pequeno_principe.container import Container
from pequeno_principe.domain.guide import (
    GuideEmbed,
    GuideError,
    GuideField,
    GuidePage,
    find_info_category,
    index_page,
    paginate,
)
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


def test_other_areas_preserve_tree_order():
    def command(name):
        return SimpleNamespace(
            qualified_name=name,
            description=name,
            default_permissions=None,
            parent=None,
            callback=lambda: None,
        )

    known = command("ping")
    unknown = [command("zebra"), command("abelha")]

    def guide(commands):
        tree = SimpleNamespace(walk_commands=lambda **kwargs: [] if kwargs else commands)
        return build_guide(tree)

    pages = guide([unknown[0], known, unknown[1]])
    others = next(page for page in pages if page.key == "Outros")
    assert others.embeds[0].fields[0].value == "/zebra — zebra · /abelha — abelha"


def test_category_and_pagination():
    cats = [SimpleNamespace(name="ℹ️ Info"), SimpleNamespace(name="✨ ÍNFÓ ✨")]
    assert find_info_category(cats) is cats[1]
    assert find_info_category(cats[:1]) is cats[0]
    assert find_info_category([SimpleNamespace(name="informação")]) is None
    lines = [f"{n}:" + "x" * 300 for n in range(90)]
    pages = paginate([GuidePage("a", "Título", [GuideEmbed("Título", "\n".join(lines))])])
    assert [
        line for page in pages for e in page.embeds for line in e.description.split("\n")
    ] == lines
    assert all(len(p.embeds) <= 10 and sum(e.size for e in p.embeds) <= 6000 for p in pages)
    assert all(len(e.title) <= 256 and len(e.description) <= 4096 for p in pages for e in p.embeds)
    with pytest.raises(ValueError):
        paginate([GuidePage("x", "x", [GuideEmbed("x", "x" * 4097)])])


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
    transport = DiscordGuideTransport(guild, lambda description, **kwargs: None)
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
    transport = DiscordGuideTransport(guild, lambda description, **kwargs: None)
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
    transport = DiscordGuideTransport(guild, lambda description, **kwargs: None)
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
        pages = [GuidePage(str(i), f"📌 Área {i}", [GuideEmbed("a", str(i))]) for i in range(2)]
        await asyncio.gather(*(service.publish(1, transport, pages) for _ in range(2)))
        assert await repo.messages(1) == [1, 2, 3]
        assert len(transport.data) == 3
        assert "https://discord.com/channels/1/1/2" in transport.data[1, 1][0].description
        transport.data.pop((1, 2))
        await service.publish(1, transport, pages)
        assert await repo.messages(1) == [1, 4, 5]
        assert "https://discord.com/channels/1/1/4" in transport.data[1, 1][0].description
        assert "https://discord.com/channels/1/1/2" not in transport.data[1, 1][0].description
        assert sorted(transport.data) == [(1, 1), (1, 4), (1, 5)]
        await service.publish(1, transport, pages[:0])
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
        games = next(p for p in pages if p.key == "Jogos")
        game_text = "\n".join(f.value for e in games.embeds for f in e.fields)
        for name in (
            "vincular riot",
            "desvincular riot",
            "tft perfil",
            "tft ranking",
            "vincular xbox",
            "desvincular xbox",
            "xbox perfil",
            "xbox ranking",
            "xbox online",
        ):
            assert f"/{name}" in game_text
        commands = [c for c in bot.tree.walk_commands() if not hasattr(c, "commands")]
        names = {c.qualified_name for c in commands if not is_admin(c)}
        admin_names = {c.qualified_name for c in commands if is_admin(c)}
        admin_roots = {name.split()[0] for name in admin_names} - {
            name.split()[0] for name in names
        }
        guide_embeds = [index_page(pages), *(e for p in pages for e in p.embeds)]
        guide_text = "\n".join(
            text
            for e in guide_embeds
            for text in (
                e.title,
                e.description,
                e.footer,
                *(v for f in e.fields for v in (f.name, f.value)),
            )
        )
        for name in admin_names | admin_roots:
            assert not re.search(rf"/{re.escape(name)}(?=$|[^\w])", guide_text)
        assert all(name in names for area in ESSENTIAL.values() for name in area)
        ids = {name.split()[0]: 123456789012345678 for name in names | admin_names}
        mentioned_pages = build_guide(bot.tree, command_ids=ids)
        occurrences = re.findall(
            r"</([^:>]+):\d+>",
            "\n".join(f.value for p in mentioned_pages for e in p.embeds for f in e.fields),
        )
        assert sorted(occurrences) == sorted(names)
        admin_pages = build_guide(bot.tree, command_ids=ids, audience="admin")
        admin_text = "\n".join(f.value for p in admin_pages for e in p.embeds for f in e.fields)
        admin_occurrences = re.findall(r"</([^:>]+):\d+>", admin_text)
        assert sorted(admin_occurrences) == sorted(admin_names)
        assert all(
            p.key == "Configuração e admin"
            for p in admin_pages
            if "/admin " in admin_text
            and any("</admin " in f.value for e in p.embeds for f in e.fields)
        )
        assert all(
            len(p.embeds) <= 10 and sum(e.size for e in p.embeds) <= 6000 for p in admin_pages
        )
        assert all(sum(e.size for e in p.embeds) <= 6000 for p in mentioned_pages)
        assert all(
            len(f.value) <= 1024 for p in mentioned_pages for e in p.embeds for f in e.fields
        )
        assert len(pages) == 8
        assert len({p.embeds[0].color for p in pages}) == 8
        assert all(len(p.embeds) <= 10 and sum(e.size for e in p.embeds) <= 6000 for p in pages)
        assert all(len(e.description) <= 4096 for p in pages for e in p.embeds)
        fields = [f for p in pages for e in p.embeds for f in e.fields]
        text = "\n".join(f.value for f in fields)
        assert all(re.search(rf"/{re.escape(name)}(?=\s|$| ·)", text) for name in names)
        assert not any("Admin" in f.name for f in fields)
        assert not any(re.search(rf"/{re.escape(name)}(?=\s|$| ·)", text) for name in admin_names)
        assert all(len(f.value) <= 1024 for f in fields)
        assert len([f for f in fields if f.inline]) == 10
        for permissions, expected, forbidden_name in (
            (discord.Permissions.none(), None, "/configurar ver"),
            (discord.Permissions(manage_guild=True), "/configurar ver", "/guia publicar"),
            (discord.Permissions(administrator=True), "/guia publicar", None),
        ):
            help_result = help_pages(bot.tree.get_commands(), permissions.value)
            admin_sections = [p.description for p in help_result if p.title == "Administração"]
            all_text = "\n".join(p.description for p in help_result)
            assert ("/configurar jogos" in all_text) == permissions.administrator
            assert (expected is None and not admin_sections) or any(
                expected in section for section in admin_sections
            )
            if forbidden_name:
                assert forbidden_name not in all_text
            assert any(p.title == "Jogos e publicações automáticas" for p in help_result)
            if expected:
                assert all_text.count(expected) == 1
    finally:
        await bot.close()


def test_mentions_new_commands_and_admin():
    def command(name, admin=False):
        return SimpleNamespace(
            qualified_name=name,
            description="Descrição própria",
            parent=None,
            checks=[],
            callback=lambda: None,
            default_permissions=discord.Permissions(manage_guild=True) if admin else None,
            type=discord.AppCommandType.chat_input,
        )

    commands = [command("tocar"), command("tocar novo"), command("cache", True)]
    tree = SimpleNamespace(walk_commands=lambda **kw: [] if kw else commands)
    page = build_guide(tree, command_ids={"tocar": 123})[0]
    fields = {f.name: f.value for f in page.embeds[0].fields}
    assert "</tocar:123>" in fields["⭐ O essencial"]
    assert "</tocar novo:123> — Descrição própria" in fields["➕ Também tem"]
    assert "🔒 Admin" not in fields
    admin_page = build_guide(tree, audience="admin")[0]
    assert {f.name: f.value for f in admin_page.embeds[0].fields}["🔒 Admin"] == "/cache"
    assert command_text(command("tocar novo"), {}) == "/tocar novo"
    context = command("Aplicativo")
    context.type = discord.AppCommandType.message
    assert command_text(context, {"Aplicativo": 123}) == "clique direito/segure > Apps > Aplicativo"


def test_help_filters_check_only_admin():
    @app_commands.command(name="restrito", description="Comando restrito")
    @permission_check(administrator=True)
    async def restricted(interaction: discord.Interaction):
        pass

    for permissions in (discord.Permissions.none(), discord.Permissions(manage_guild=True)):
        assert all(
            "/restrito" not in page.description
            for page in help_pages([restricted], permissions.value)
        )
    pages = help_pages([restricted], discord.Permissions(administrator=True).value)
    assert any(page.title == "Administração" and "/restrito" in page.description for page in pages)


def test_empty_default_permissions_are_admin():
    command = SimpleNamespace(
        default_permissions=discord.Permissions.none(), parent=None, callback=lambda: None
    )
    assert is_admin(command)


async def test_command_id_cache_and_fallback():
    global_command = SimpleNamespace(name="tocar", id=1, type=discord.AppCommandType.chat_input)
    guild_command = SimpleNamespace(name="tocar", id=2, type=discord.AppCommandType.chat_input)
    tree = SimpleNamespace(
        fetch_commands=AsyncMock(side_effect=[[global_command], [guild_command]])
    )
    cog = Guide(SimpleNamespace(tree=tree), None)
    guild = SimpleNamespace(id=42)
    assert await cog.fetch_ids(guild) == {"tocar": 2}
    assert await cog.fetch_ids(guild) == {"tocar": 2}
    assert tree.fetch_commands.await_count == 2
    cog.command_ids.clear()
    tree.fetch_commands.side_effect = [OSError(), [guild_command]]
    assert await cog.fetch_ids(guild) == {"tocar": 2}


@pytest.mark.parametrize("first_results", [[OSError(), OSError()], [[], []]])
async def test_command_id_cache_retries_empty_results(first_results):
    command = SimpleNamespace(name="tocar", id=2, type=discord.AppCommandType.chat_input)
    tree = SimpleNamespace(fetch_commands=AsyncMock(side_effect=[*first_results, [command], []]))
    cog = Guide(SimpleNamespace(tree=tree), None)
    guild = SimpleNamespace(id=42)

    assert await cog.fetch_ids(guild) == {}
    assert guild.id not in cog.command_ids
    assert await cog.fetch_ids(guild) == {"tocar": 2}
    assert await cog.fetch_ids(guild) == {"tocar": 2}
    assert tree.fetch_commands.await_count == 4


def test_field_pagination():
    values = "\n".join(["<@123> " + "x" * 400] * 6)
    fields = (GuideField("Nome", values),) + tuple(GuideField(str(i), "v" * 900) for i in range(30))
    pages = paginate([GuidePage("a", "Área", [GuideEmbed("Título", "d", 123, fields, "rodapé")])])
    embeds = [e for p in pages for e in p.embeds]
    fragments = [f for e in embeds for f in e.fields if f.name.startswith("Nome")]
    assert "\n".join(f.value for f in fragments) == values
    assert all(f.name == "Nome (continuação)" for f in fragments[1:])
    assert all(len(e.fields) <= 25 and len(e.description) <= 4096 for e in embeds)
    assert all(len(f.name) <= 256 and len(f.value) <= 1024 for e in embeds for f in e.fields)
    assert all(sum(e.size for e in p.embeds) <= 6000 and len(p.embeds) <= 10 for p in pages)
    with pytest.raises(ValueError):
        paginate(
            [GuidePage("a", "a", [GuideEmbed("a", "", fields=(GuideField("x", "x" * 1025),))])]
        )


async def test_preview_is_private_and_uses_configured_timezone():
    tree = SimpleNamespace(
        walk_commands=lambda **kwargs: [], fetch_commands=AsyncMock(return_value=[])
    )
    container = SimpleNamespace(
        clock=SimpleNamespace(now=lambda: datetime(2025, 1, 1, 1, tzinfo=UTC)),
        settings=SimpleNamespace(timezone=ZoneInfo("America/Fortaleza")),
        guide=SimpleNamespace(publish=AsyncMock()),
    )
    cog = Guide(SimpleNamespace(tree=tree), container)
    interaction = SimpleNamespace(
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
        guild=SimpleNamespace(id=1),
    )
    await Guide.preview.callback(cog, interaction)
    interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
    container.guide.publish.assert_not_awaited()
    calls = interaction.followup.send.await_args_list
    assert calls and all(call.kwargs["ephemeral"] for call in calls)
    embeds = [e for call in calls for e in call.kwargs["embeds"]]
    assert "https://discord.com/channels/" not in embeds[0].description
    assert all(e.footer.text == "Atualizado em 31/12/2024" for e in embeds[1:])
    assert all(sum(len(e) for e in call.kwargs["embeds"]) <= 6000 for call in calls)


async def test_admin_guide_is_private():
    cog = Guide(None, None)
    cog.pages = AsyncMock(return_value=[GuidePage("x", "📌 Área", [GuideEmbed("x", "y")])])
    interaction = SimpleNamespace(
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
        guild=SimpleNamespace(id=1),
    )
    await Guide.admin.callback(cog, interaction)
    cog.pages.assert_awaited_once_with(interaction.guild, audience="admin")
    for call in interaction.followup.send.await_args_list:
        assert call.kwargs["ephemeral"]
        assert call.kwargs["allowed_mentions"].to_dict() == {"parse": []}
        assert len(call.kwargs["embeds"]) <= 10
        assert sum(len(e) for e in call.kwargs["embeds"]) <= 6000


async def test_large_guide_preview_and_publication_embeds(tmp_path):
    areas = [
        GuidePage(
            str(area),
            f"📌 Área {area}",
            [
                GuideEmbed(
                    f"Título {area}-{i}",
                    str(i) * 990,
                    123,
                    (GuideField("Campo", f"Valor {i}", i % 2 == 0),),
                    "Rodapé",
                )
                for i in range(6)
            ],
        )
        for area in range(2)
    ]
    pages = paginate(areas)
    cog = Guide(None, None)
    cog.pages = AsyncMock(return_value=pages)
    interaction = SimpleNamespace(
        response=SimpleNamespace(defer=AsyncMock()),
        followup=SimpleNamespace(send=AsyncMock()),
        guild=SimpleNamespace(id=1),
    )
    await Guide.preview.callback(cog, interaction)
    preview = [call.kwargs["embeds"] for call in interaction.followup.send.await_args_list]

    messages = {}

    async def send(**kwargs):
        message_id = len(messages) + 1
        messages[message_id] = kwargs["embeds"]
        return SimpleNamespace(id=message_id)

    async def fetch(message_id):
        async def edit(**kwargs):
            messages[message_id] = kwargs["embeds"]

        return SimpleNamespace(edit=edit)

    channel = SimpleNamespace(send=send, fetch_message=fetch)
    transport = DiscordGuideTransport(SimpleNamespace(get_channel=lambda _: channel), embed)
    transport.channel = AsyncMock(return_value=2)
    db = Database(tmp_path / "large-guide.db")
    await db.open()
    try:
        await db.migrate()
        await GuideService(SQLiteGuideRepository(db)).publish(1, transport, pages)
    finally:
        await db.close()

    def expected(item):
        return {
            "flags": 0,
            "color": 123,
            "type": "rich",
            "title": item.title,
            "description": item.description,
            "footer": {"text": "Rodapé"},
            "fields": [{"name": f.name, "value": f.value, "inline": f.inline} for f in item.fields],
        }

    expected_embeds = [expected(item) for area in areas for item in area.embeds]
    assert [len(group) for group in preview] == [6, 5, 2]
    assert [e.to_dict() for group in preview for e in group][1:] == expected_embeds
    assert [len(group) for group in messages.values()] == [1, 5, 1, 5, 1]
    assert [e.to_dict() for group in list(messages.values())[1:] for e in group] == expected_embeds
    assert preview[0][0].description == (
        "Bem-vindo ao Pequeno Príncipe!\nDescubra o que posso fazer no servidor.\n"
        "Escolha uma área para começar:\n\n📌 Área 0 — Conheça os comandos desta área.\n"
        "📌 Área 1 — Conheça os comandos desta área."
    )
    assert messages[1][0].description == preview[0][0].description.replace(
        "📌 Área 0", "📌 [Área 0](https://discord.com/channels/1/2/2)"
    ).replace("📌 Área 1", "📌 [Área 1](https://discord.com/channels/1/2/4)")
    assert all(call.kwargs["ephemeral"] for call in interaction.followup.send.await_args_list)
    assert all(
        call.kwargs["allowed_mentions"].to_dict() == {"parse": []}
        for call in interaction.followup.send.await_args_list
    )


async def test_migration_from_two_old_messages(tmp_path):
    db = Database(tmp_path / "migration.db")
    await db.open()
    try:
        await db.migrate()
        repo, transport = SQLiteGuideRepository(db), Transport()
        await repo.set_channel(1, 1)
        for i in range(2):
            message_id = await transport.send(
                1, [GuideEmbed("antigo", "x"), GuideEmbed("extra", "y")]
            )
            await repo.save(1, 1, i, message_id)
        pages = [GuidePage(str(i), f"📌 Área {i}", [GuideEmbed(str(i), "nova")]) for i in range(8)]
        await GuideService(repo).publish(1, transport, pages)
        assert await repo.messages(1) == list(range(1, 10))
        assert len(transport.data[1, 1]) == len(transport.data[1, 2]) == 1
        assert transport.data[1, 2][0].description == "nova"
    finally:
        await db.close()
