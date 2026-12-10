import contextlib

import discord

from pequeno_principe.domain.shop import normalize_name
from pequeno_principe.ports.shop import ShopRequest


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
    def _name(request):
        return f"Cor {request.user_id}" if request.kind == "cor" else request.value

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
        name = normalize_name(self._name(request))
        if any(normalize_name(other.name) == name and other != role for other in guild.roles):
            raise ValueError("Já existe outro cargo com esse nome. Escolha outro nome.")

    async def apply(self, request: ShopRequest) -> tuple[int, bool]:
        guild, member, me, role = self._objects(request)
        name = self._name(request)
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
