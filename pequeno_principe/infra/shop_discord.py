import contextlib

import discord

from pequeno_principe.domain.shop import normalize_name
from pequeno_principe.ports.shop import NicknameUnavailable, ShopRequest


class DiscordNicknameManager:
    def __init__(self, bot):
        self.bot = bot

    async def _member(self, guild_id, user_id):
        guild = self.bot.get_guild(guild_id)
        if guild is None:
            raise NicknameUnavailable("Servidor indisponível")
        try:
            member = await guild.fetch_member(user_id)
        except (discord.NotFound, discord.Forbidden) as error:
            raise NicknameUnavailable("Membro indisponível") from error
        me = guild.me
        if (
            me is None
            or not me.guild_permissions.manage_nicknames
            or member.bot
            or member.id == guild.owner_id
            or member.top_role >= me.top_role
        ):
            raise NicknameUnavailable("Sem permissão para alterar o apelido")
        return member

    async def check(self, guild_id, user_id):
        try:
            return (await self._member(guild_id, user_id)).nick
        except NicknameUnavailable as error:
            raise ValueError(
                "Não consigo mudar o apelido dessa pessoa. Confira se ela não é bot ou dona "
                "do servidor, se meu cargo está acima do dela e se tenho Gerenciar apelidos."
            ) from error

    async def apply(self, guild_id, user_id, nickname):
        member = await self._member(guild_id, user_id)
        await member.edit(nick=nickname, reason="Compra de apelido temporário")

    async def restore(self, record):
        member = await self._member(record.guild_id, record.user_id)
        if member.nick == record.new_nick:
            try:
                await member.edit(nick=record.previous_nick, reason="Fim do apelido temporário")
            except (discord.Forbidden, discord.NotFound) as error:
                raise NicknameUnavailable("Não é possível restaurar o apelido") from error


class DiscordRoleManager:
    def __init__(self, bot):
        self.bot = bot

    def _objects(self, request):
        guild = self.bot.get_guild(request.guild_id)
        if guild is None:
            raise ValueError("Não encontrei este servidor.")
        member = guild.get_member(request.user_id)
        me = guild.me
        if member is None or me is None:
            raise ValueError("Não encontrei você ou meu cargo neste servidor.")
        role = guild.get_role(request.role_id) if request.role_id else None
        return guild, member, me, role

    @staticmethod
    def _name(request, guild, member, role):
        if request.kind != "cor":
            return request.value
        display = member.display_name.replace("@", "").strip() or "Pessoa"
        base = f"🎨 {display}"
        used = {normalize_name(other.name) for other in guild.roles if other != role}
        name = base[:100]
        if normalize_name(name) in used:
            suffix = f" · {request.user_id}"
            name = base[: 100 - len(suffix)] + suffix
            counter = 2
            while normalize_name(name) in used:
                suffix = f" · {request.user_id}-{counter}"
                name = base[: 100 - len(suffix)] + suffix
                counter += 1
        return name

    async def check(self, request: ShopRequest) -> None:
        guild, member, me, role = self._objects(request)
        if not me.guild_permissions.manage_roles:
            raise ValueError("Preciso da permissão Gerenciar cargos para fazer isso.")
        if me.top_role <= guild.default_role or (
            role and (role >= me.top_role or role.managed or role.is_default())
        ):
            raise ValueError("Meu cargo precisa ficar acima do cargo que vou gerenciar.")
        if member == guild.owner or (member != me and member.top_role >= me.top_role):
            raise ValueError(
                "Meu cargo precisa ficar acima dos seus cargos para eu atribuir o novo cargo."
            )
        name = normalize_name(self._name(request, guild, member, role))
        if any(normalize_name(other.name) == name and other != role for other in guild.roles):
            raise ValueError("Já existe outro cargo com esse nome. Escolha outro nome.")

    async def apply(self, request: ShopRequest) -> tuple[int, bool]:
        guild, member, me, role = self._objects(request)
        name = self._name(request, guild, member, role)
        color = (
            discord.Color(int(request.value[1:], 16))
            if request.kind == "cor"
            else discord.Color.default()
        )
        created = role is None
        if created:
            role = await guild.create_role(
                name=name,
                colour=color,
                permissions=discord.Permissions.none(),
                mentionable=False,
                hoist=False,
                reason="Compra na loja",
            )
        else:
            role = await role.edit(
                name=name,
                colour=color,
                permissions=discord.Permissions.none(),
                mentionable=False,
                hoist=False,
                reason="Compra na loja",
            )
        try:
            if role not in member.roles:
                await member.add_roles(role, reason="Compra na loja")
        except BaseException:
            if created:
                with contextlib.suppress(discord.HTTPException):
                    await role.delete(reason="Compra não concluída")
            raise
        positioned = True
        if request.kind == "cor":
            try:
                await guild.edit_role_positions(
                    positions={role: me.top_role.position - 1}, reason="Destacar cor da loja"
                )
            except discord.HTTPException:
                positioned = False
        return role.id, positioned
