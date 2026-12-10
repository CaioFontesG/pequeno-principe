import discord

from pequeno_principe.domain.guide import GuideError, find_info_category

CHANNEL_NAME = "📖・guia-do-bot"
EVERYONE = {
    "view_channel": True,
    "read_message_history": True,
    "send_messages": False,
    "send_messages_in_threads": False,
    "create_public_threads": False,
    "create_private_threads": False,
}
BOT = {
    "view_channel": True,
    "send_messages": True,
    "embed_links": True,
    "read_message_history": True,
}
NAMES = {
    "manage_channels": "Gerenciar canais",
    "manage_roles": "Gerenciar cargos",
    "view_channel": "Ver canal",
    "read_message_history": "Ler histórico de mensagens",
    "send_messages": "Enviar mensagens",
    "send_messages_in_threads": "Enviar mensagens em tópicos",
    "create_public_threads": "Criar tópicos públicos",
    "create_private_threads": "Criar tópicos privados",
    "embed_links": "Inserir links",
}


def check_permissions(permissions, names):
    missing = [NAMES[name] for name in names if not getattr(permissions, name)]
    if missing:
        raise GuideError("Libere estas permissões no cargo do bot: " + ", ".join(missing) + ".")


class DiscordGuideTransport:
    def __init__(self, guild, embed_factory):
        self.guild = guild
        self.embed_factory = embed_factory
        self.channels = {}

    async def channel(self, saved_id):
        created = False
        channel = (
            (self.channels.get(saved_id) or self.guild.get_channel(saved_id)) if saved_id else None
        )
        if not isinstance(channel, discord.TextChannel):
            category = find_info_category(self.guild.categories)
            channel = (
                next(
                    (
                        c
                        for c in [*self.channels.values(), *category.text_channels]
                        if c.name == CHANNEL_NAME
                    ),
                    None,
                )
                if category
                else None
            )
            if channel is None:
                if category is None:
                    raise GuideError(
                        "Crie uma categoria chamada info para eu criar o canal do guia."
                    )
                check_permissions(
                    self.guild.me.guild_permissions,
                    {"manage_channels", "manage_roles", *EVERYONE, *BOT},
                )
                check_permissions(
                    category.permissions_for(self.guild.me), {"view_channel", "manage_channels"}
                )
                channel = await self.guild.create_text_channel(CHANNEL_NAME, category=category)
                self.channels[channel.id] = channel
                created = True
        changes = []
        for target, desired in ((self.guild.me, BOT), (self.guild.default_role, EVERYONE)):
            overwrite = channel.overwrites_for(target)
            if created or any(getattr(overwrite, name) != value for name, value in desired.items()):
                for name, value in desired.items():
                    setattr(overwrite, name, value)
                changes.append((target, overwrite))
        if changes:
            check_permissions(self.guild.me.guild_permissions, {"manage_roles", *EVERYONE, *BOT})
            check_permissions(
                channel.permissions_for(self.guild.me), {"view_channel", "manage_roles"}
            )
            for target, overwrite in changes:
                await channel.set_permissions(target, overwrite=overwrite)
        else:
            check_permissions(channel.permissions_for(self.guild.me), BOT)
        self.channels[channel.id] = channel
        return channel.id

    def get_channel(self, channel_id):
        channel = self.channels.get(channel_id) or self.guild.get_channel(channel_id)
        if channel is None:
            raise GuideError("Não encontrei o canal do guia. Tente publicar novamente.")
        return channel

    async def exists(self, channel_id, message_id):
        try:
            await self.get_channel(channel_id).fetch_message(message_id)
            return True
        except discord.NotFound:
            return False

    async def edit(self, channel_id, message_id, embeds):
        message = await self.get_channel(channel_id).fetch_message(message_id)
        await message.edit(
            embeds=[self.embed_factory(e.description, title=e.title) for e in embeds],
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def send(self, channel_id, embeds):
        message = await self.get_channel(channel_id).send(
            embeds=[self.embed_factory(e.description, title=e.title) for e in embeds],
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return message.id

    async def delete(self, channel_id, message_id):
        try:
            message = await self.get_channel(channel_id).fetch_message(message_id)
            await message.delete()
        except discord.NotFound:
            pass
