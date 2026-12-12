import asyncio
import contextlib

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.domain.betting import parimutuel_payout
from pequeno_principe.domain.wallet import InsufficientFunds


def render(bet):
    statuses = {
        "open": "Aberta",
        "closed": "Apostas encerradas",
        "cancelled": "Cancelada",
        "resolved_0": f"Venceu: {bet.side_a}",
        "resolved_1": f"Venceu: {bet.side_b}",
    }
    lines = []
    for side, label in enumerate((bet.side_a, bet.side_b)):
        people = [(user, amount) for user, (chosen, amount) in bet.stakes.items() if chosen == side]
        details = ", ".join(f"<@{user}> ({amount})" for user, amount in people[:20])
        if len(people) > 20:
            details += f" e mais {len(people) - 20}"
        lines.append(
            f"**{discord.utils.escape_markdown(label)}** • "
            f"{sum(amount for _, amount in people)} moedas • {len(people)} pessoa(s)\n"
            f"{details or 'Ainda ninguém'}"
        )
    if bet.status.startswith("resolved_"):
        side = int(bet.status[-1])
        if not any(chosen == side for chosen, _ in bet.stakes.values()):
            lines.append("Ninguém apostou no lado vencedor; as apostas foram reembolsadas.")
        elif bet.stakes:
            payouts = parimutuel_payout(bet.stakes, side)
            lines.append(f"**Total pago aos vencedores:** {sum(payouts.values())} moedas")
    return embed(
        f"{discord.utils.escape_markdown(bet.question)}\n\n"
        + "\n\n".join(lines)
        + f"\n\n**Pote:** {sum(amount for _, amount in bet.stakes.values())} moedas\n"
        + f"**Estado:** {discord.utils.escape_markdown(statuses[bet.status])}",
        title=f"Aposta #{bet.id}",
    )


def view_for(bet):
    view = discord.ui.View(timeout=None)
    if bet.status == "open":
        for side, label in enumerate((bet.side_a, bet.side_b)):
            view.add_item(BetButton(bet.id, str(side), label[:80], discord.ButtonStyle.primary))
        view.add_item(BetButton(bet.id, "close", "Fechar apostas", discord.ButtonStyle.secondary))
    if bet.status == "closed":
        view.add_item(
            BetButton(
                bet.id, "0", f"Venceu: {bet.side_a}"[:80], discord.ButtonStyle.success, resolve=True
            )
        )
        view.add_item(
            BetButton(
                bet.id, "1", f"Venceu: {bet.side_b}"[:80], discord.ButtonStyle.success, resolve=True
            )
        )
    if bet.status in ("open", "closed"):
        view.add_item(
            BetButton(bet.id, "cancel", "Cancelar e reembolsar", discord.ButtonStyle.danger)
        )
    return view


class StakeModal(discord.ui.Modal, title="Entrar na aposta"):
    amount = discord.ui.TextInput(label="Quantas moedas?", max_length=19, placeholder="Ex.: 100")

    def __init__(self, bet_id, side, label):
        super().__init__(title=f"Apostar: {label}"[:45])
        self.bet_id, self.side = bet_id, side

    async def on_submit(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            value = str(self.amount).strip()
            if not value.isascii() or not value.isdecimal():
                raise ValueError("Informe um número inteiro positivo.")
            bet = await interaction.client.container.betting.join(
                interaction.guild_id, self.bet_id, interaction.user.id, self.side, int(value)
            )
        except InsufficientFunds:
            await respond(interaction, "Você não tem moedas suficientes para essa aposta.")
            return
        except ValueError as error:
            await respond(interaction, str(error))
            return
        await interaction.client.get_cog("Betting").refresh(
            interaction, bet.id, interaction.message
        )
        total = bet.stakes[interaction.user.id][1]
        previous = total - int(value)
        label = (bet.side_a, bet.side_b)[self.side]
        receipt = (
            f"Lado: {label}\nDebitado agora: {value} moedas\nTotal nesse lado: {total} moedas."
        )
        if previous:
            receipt += f"\nVocê já tinha {previous}; agora são {total}. O valor foi somado."
        await respond(interaction, receipt)


class Confirm(discord.ui.View):
    def __init__(self, bet_id, action, message):
        super().__init__(timeout=60)
        self.bet_id, self.action, self.message = bet_id, action, message

    @discord.ui.button(label="Confirmar", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction, button):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            bet = await interaction.client.container.betting.transition(
                interaction.guild_id,
                self.bet_id,
                interaction.user.id,
                interaction.user.guild_permissions.manage_guild,
                self.action,
            )
        except ValueError as error:
            await respond(interaction, str(error))
            return
        self.stop()
        await interaction.client.get_cog("Betting").refresh(interaction, bet.id, self.message)
        await respond(interaction, "Prontinho! A aposta foi atualizada.")

    @discord.ui.button(label="Voltar", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        self.stop()
        await interaction.response.edit_message(
            content="Tudo bem, nenhuma mudança feita.", view=None
        )


class BetButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"bet:(?P<bet_id>[0-9]+):(?P<action>join0|join1|close|cancel|resolve0|resolve1)",
):
    def __init__(self, bet_id, action, label, style, *, resolve=False):
        if action in ("0", "1"):
            action = ("resolve" if resolve else "join") + action
        self.bet_id, self.action = bet_id, action
        super().__init__(
            discord.ui.Button(label=label, style=style, custom_id=f"bet:{bet_id}:{action}")
        )

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["bet_id"]), match["action"], item.label, item.style)

    async def callback(self, interaction):
        if not interaction.guild_id:
            await respond(interaction, "Use este botão dentro do servidor.")
            return
        if self.action.startswith("join"):
            await interaction.response.send_modal(
                StakeModal(self.bet_id, int(self.action[-1]), self.item.label)
            )
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            bet = await interaction.client.container.betting.repository.get(
                interaction.guild_id, self.bet_id
            )
            if (
                interaction.user.id != bet.creator_id
                and not interaction.user.guild_permissions.manage_guild
            ):
                raise ValueError("Só quem criou a aposta ou gerencia o servidor pode fazer isso.")
        except ValueError as error:
            await respond(interaction, str(error))
            return
        action = self.action[-1] if self.action.startswith("resolve") else self.action
        description = {
            "close": "Fechar as apostas? Ninguém mais poderá entrar.",
            "cancel": "Cancelar e devolver todas as moedas?",
            "0": f"Confirmar a vitória de {bet.side_a}?",
            "1": f"Confirmar a vitória de {bet.side_b}?",
        }[action]
        await interaction.followup.send(
            embed=embed(discord.utils.escape_markdown(description)),
            view=Confirm(self.bet_id, action, interaction.message),
            ephemeral=True,
        )


class Betting(commands.Cog):
    aposta = app_commands.Group(name="aposta", description="Apostas entre amigos", guild_only=True)

    def __init__(self, bot, container):
        self.bot, self.service = bot, container.betting
        self.refresh_lock = asyncio.Lock()

    async def refresh(self, interaction, bet_id, message):
        if message:
            async with self.refresh_lock:
                bet = await self.service.repository.get(interaction.guild_id, bet_id)
                with contextlib.suppress(discord.HTTPException):
                    await message.edit(
                        embed=render(bet),
                        view=view_for(bet),
                        allowed_mentions=discord.AllowedMentions.none(),
                    )

    @aposta.command(name="criar", description="Crie uma aposta entre amigos")
    async def create(
        self,
        interaction: discord.Interaction,
        pergunta: app_commands.Range[str, 1, 200],
        lado_a: app_commands.Range[str, 1, 80],
        lado_b: app_commands.Range[str, 1, 80],
    ):
        await interaction.response.defer(thinking=True)
        try:
            bet = await self.service.create(
                interaction.guild_id, interaction.user.id, pergunta, lado_a, lado_b
            )
        except ValueError as error:
            await respond(interaction, str(error))
            return
        message = await interaction.followup.send(
            embed=render(bet),
            view=view_for(bet),
            allowed_mentions=discord.AllowedMentions.none(),
            wait=True,
        )
        await self.service.repository.set_message(
            interaction.guild_id, bet.id, message.channel.id, message.id
        )

    @aposta.command(name="lista", description="Veja as apostas abertas")
    async def list_bets(
        self, interaction: discord.Interaction, pagina: app_commands.Range[int, 1, 1000000] = 1
    ):
        await interaction.response.defer(ephemeral=True, thinking=True)
        bets = await self.service.repository.list_open(interaction.guild_id, pagina)
        lines = [
            f"**#{bet.id}** • {discord.utils.escape_markdown(bet.question)}"
            + (
                f" • [Ir à aposta](https://discord.com/channels/{bet.guild_id}/{bet.channel_id}/{bet.message_id})"
                if bet.message_id
                else ""
            )
            for bet in bets
        ]
        await respond(
            interaction,
            "\n".join(lines) or "Nenhuma aposta aberta por aqui.",
            title=f"Apostas abertas • página {pagina}",
        )


async def setup(bot, container):
    bot.add_dynamic_items(BetButton)
    await bot.add_cog(Betting(bot, container))
