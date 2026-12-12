import logging

import discord

from pequeno_principe.domain.guide import GuideError, find_info_category

log = logging.getLogger(__name__)

CHANNEL_NAME = "📖・guia-do-bot"
CATEGORY_TIP = (
    "Na categoria info, adicione o cargo do bot nas permissões e libere: Ver canais, "
    "Enviar mensagens, Inserir links, Ver histórico de mensagens e Gerenciar permissões."
)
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

    def _can_override_category(self, channel):
        return any(
            channel.overwrites_for(target).manage_roles is True
            for target in (self.guild.me, *self.guild.me.roles)
        )

    def _check_category(self, category, source, changes):
        if category is None or self._can_override_category(source):
            return
        permissions = category.permissions_for(self.guild.me)
        if any(
            value is True
            and getattr(existing, name) is not True
            and not getattr(permissions, name, False)
            for existing, desired in changes
            for name, value in desired.items()
        ):
            raise GuideError(CATEGORY_TIP)

    def _failure(self, exc, stage, channel_id=None, overwrite=None):
        missing = []
        if overwrite is not None:
            permissions = self.guild.me.guild_permissions
            missing = sorted(
                name
                for name, value in overwrite
                if value is not None and not getattr(permissions, name, False)
            )
        log.warning(
            "Guia: etapa=%s status=%s code=%s text=%s guild_id=%s canal_id=%s "
            "permissoes_ausentes=%s",
            stage,
            exc.status,
            exc.code,
            exc.text,
            self.guild.id,
            channel_id,
            missing,
        )
        tips = {
            50013: "Confira as permissões do cargo do bot e do canal.",
            50001: "O administrador precisa liberar Ver canal para o bot no canal e na categoria.",
            60003: (
                "O servidor exige 2FA: o dono do bot precisa ativar 2FA "
                "ou o administrador desligar essa exigência."
            ),
        }
        return GuideError(
            f"Falha na etapa {stage} (código {exc.code}). "
            + tips.get(exc.code, "Tente novamente ou confira as permissões do bot.")
        )

    async def _call(self, stage, operation, channel_id=None, overwrite=None):
        try:
            return await operation()
        except discord.NotFound:
            raise
        except discord.HTTPException as exc:
            raise self._failure(exc, stage, channel_id, overwrite) from exc

    async def _set_permissions(self, channel, target, desired, label):
        existing = channel.overwrites_for(target)
        permissions = self.guild.me.guild_permissions
        for level in (1, 2, 3):
            overwrite = discord.PermissionOverwrite()
            if level != 3:
                for name, value in existing:
                    if value is not None and (
                        level == 1
                        or (
                            getattr(permissions, name, False)
                            and (name != "manage_roles" or permissions.administrator)
                        )
                    ):
                        setattr(overwrite, name, value)
            for name, value in desired.items():
                setattr(overwrite, name, value)
            stage = f"configurar permissões de {label}"
            try:
                await channel.set_permissions(target, overwrite=overwrite)
            except discord.HTTPException as exc:
                if isinstance(exc, discord.Forbidden) and exc.code == 50013 and level < 3:
                    self._failure(exc, stage, channel.id, overwrite)
                    continue
                error = self._failure(exc, stage, channel.id, overwrite)
                if exc.code == 50013:
                    tip = CATEGORY_TIP
                    if label == "@everyone" and channel.category is not None:
                        permissions = channel.category.permissions_for(self.guild.me)
                        missing = [
                            NAMES[name]
                            for name, value in desired.items()
                            if getattr(existing, name) != value
                            and not getattr(permissions, name, False)
                            and value is False
                        ]
                        if missing:
                            tip += " Libere também: " + ", ".join(missing) + "."
                    error = GuideError(f"Falha na etapa {stage} (código 50013). {tip}")
                raise error from exc
            log.info(
                "Guia: permissões de %s aplicadas no nível %s guild_id=%s canal_id=%s",
                label,
                level,
                self.guild.id,
                channel.id,
            )
            return

    async def channel(self, saved_id):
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
                self._check_category(
                    category,
                    category,
                    [
                        (category.overwrites_for(target), desired)
                        for target, desired in (
                            (self.guild.me, BOT),
                            (self.guild.default_role, EVERYONE),
                        )
                    ],
                )
                try:
                    channel = await self.guild.create_text_channel(CHANNEL_NAME, category=category)
                except discord.HTTPException as exc:
                    error = self._failure(exc, "criar canal sincronizado", category.id)
                    if not isinstance(exc, discord.Forbidden):
                        raise error from exc
                    overwrites = {
                        self.guild.me: discord.PermissionOverwrite(**BOT),
                        self.guild.default_role: discord.PermissionOverwrite(**EVERYONE),
                    }
                    channel = await self._call(
                        "criar canal com permissões explícitas",
                        lambda: self.guild.create_text_channel(
                            CHANNEL_NAME, category=category, overwrites=overwrites
                        ),
                        category.id,
                    )
                self.channels[channel.id] = channel
        changes = []
        for target, desired, label in (
            (self.guild.me, BOT, "bot"),
            (self.guild.default_role, EVERYONE, "@everyone"),
        ):
            overwrite = channel.overwrites_for(target)
            if any(getattr(overwrite, name) != value for name, value in desired.items()):
                changes.append((target, desired, label))
        if changes:
            self._check_category(
                channel.category,
                channel,
                [(channel.overwrites_for(target), desired) for target, desired, _ in changes],
            )
            check_permissions(self.guild.me.guild_permissions, {"manage_roles", *EVERYONE, *BOT})
            effective = channel.permissions_for(self.guild.me)
            if not effective.view_channel:
                raise GuideError(
                    "Falha na etapa configurar permissões do bot (código 50001). "
                    "O administrador precisa liberar Ver canal para o bot no canal e na categoria."
                )
            check_permissions(effective, {"manage_roles"})
            for target, desired, label in changes:
                await self._set_permissions(channel, target, desired, label)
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
            await self._call(
                "buscar mensagem",
                lambda: self.get_channel(channel_id).fetch_message(message_id),
                channel_id,
            )
            return True
        except discord.NotFound:
            return False

    def render(self, item):
        result = self.embed_factory(
            item.description, title=item.title, color=item.color, footer=item.footer
        )
        for field in item.fields:
            result.add_field(name=field.name, value=field.value, inline=field.inline)
        return result

    async def edit(self, channel_id, message_id, embeds):
        message = await self._call(
            "buscar mensagem",
            lambda: self.get_channel(channel_id).fetch_message(message_id),
            channel_id,
        )
        await self._call(
            "editar mensagem",
            lambda: message.edit(
                embeds=[self.render(e) for e in embeds],
                allowed_mentions=discord.AllowedMentions.none(),
            ),
            channel_id,
        )

    async def send(self, channel_id, embeds):
        message = await self._call(
            "enviar mensagem",
            lambda: self.get_channel(channel_id).send(
                embeds=[self.render(e) for e in embeds],
                allowed_mentions=discord.AllowedMentions.none(),
            ),
            channel_id,
        )
        return message.id

    async def delete(self, channel_id, message_id):
        try:
            message = await self._call(
                "buscar mensagem",
                lambda: self.get_channel(channel_id).fetch_message(message_id),
                channel_id,
            )
            await self._call("excluir mensagem", message.delete, channel_id)
        except discord.NotFound:
            pass
