import discord

from pequeno_principe.bot.responses import embed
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
    def __init__(self, guild):
        self.guild = guild

    async def channel(self, saved_id):
        channel = self.guild.get_channel(saved_id) if saved_id else None
        if not isinstance(channel, discord.TextChannel):
            category = find_info_category(self.guild.categories)
            channel = (
                next((c for c in category.text_channels if c.name == CHANNEL_NAME), None)
                if category
                else None
            )
            if channel is None:
                if category is None:
                    raise GuideError(
                        "Crie uma categoria chamada info para eu criar o canal do guia."
                    )
                check_permissions(
                    category.permissions_for(self.guild.me),
                    {"manage_channels", "manage_roles", *EVERYONE, *BOT},
                )
                overwrites = dict(category.overwrites)
                for target, desired in ((self.guild.default_role, EVERYONE), (self.guild.me, BOT)):
                    overwrite = overwrites.get(target, discord.PermissionOverwrite())
                    for name, value in desired.items():
                        setattr(overwrite, name, value)
                    overwrites[target] = overwrite
                channel = await self.guild.create_text_channel(
                    CHANNEL_NAME, category=category, overwrites=overwrites
                )
        changes = []
        for target, desired in ((self.guild.default_role, EVERYONE), (self.guild.me, BOT)):
            overwrite = channel.overwrites_for(target)
            if any(getattr(overwrite, name) != value for name, value in desired.items()):
                for name, value in desired.items():
                    setattr(overwrite, name, value)
                changes.append((target, overwrite))
        if changes:
            check_permissions(
                channel.permissions_for(self.guild.me), {"manage_roles", *EVERYONE, *BOT}
            )
            for target, overwrite in changes:
                await channel.set_permissions(target, overwrite=overwrite)
        check_permissions(channel.permissions_for(self.guild.me), BOT)
        return channel.id

    def get_channel(self, channel_id):
        channel = self.guild.get_channel(channel_id)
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
            embeds=[embed(e.description, title=e.title) for e in embeds],
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def send(self, channel_id, embeds):
        message = await self.get_channel(channel_id).send(
            embeds=[embed(e.description, title=e.title) for e in embeds],
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return message.id

    async def delete(self, channel_id, message_id):
        try:
            message = await self.get_channel(channel_id).fetch_message(message_id)
            await message.delete()
        except discord.NotFound:
            pass
