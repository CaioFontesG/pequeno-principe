import asyncio
import logging

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import embed, notice_card, respond, respond_card
from pequeno_principe.bot.views import ExpiringConfirmationView
from pequeno_principe.domain.shop import (
    ITEMS,
    validate_color,
    validate_nickname,
    validate_role_name,
)
from pequeno_principe.domain.wallet import InsufficientFunds
from pequeno_principe.ports.shop import ShopRequest
from pequeno_principe.services.shop import RefundFailed

logger = logging.getLogger(__name__)


class PurchaseConfirmation(ExpiringConfirmationView):
    def __init__(self, service, request):
        super().__init__(timeout=120)
        self.service, self.request = service, request
        self.claimed = False
        self.message = None

    @discord.ui.button(label="Confirmar compra", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if (
            interaction.user.id != self.request.user_id
            or interaction.guild_id != self.request.guild_id
        ):
            await respond(interaction, "Essa confirmação pertence a outra pessoa.")
            return
        if self.claimed:
            await respond(interaction, "Essa compra já está sendo processada.")
            return
        self.claimed = True
        self.stop()
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(view=self)
        try:
            positioned = await self.service.buy(self.request)
        except InsufficientFunds:
            await respond(interaction, "Você não tem moedas suficientes para essa compra.")
        except ValueError as error:
            await respond(interaction, str(error))
        except RefundFailed:
            await respond_card(
                interaction,
                notice_card(
                    "Não consegui devolver as moedas. Peça ajuda a um administrador do servidor.",
                    title="Não consegui concluir a compra",
                ),
            )
        except Exception:
            logger.exception("Falha na compra")
            await respond_card(
                interaction,
                notice_card(
                    "Não consegui concluir a compra. Se houve cobrança, ela foi estornada.",
                    title="Não consegui concluir a compra",
                ),
            )
        else:
            message = (
                "Compra concluída! O apelido ficará por 24 horas. ✨"
                if self.request.kind == "apelido"
                else "Compra concluída! Seu cargo está pronto. ✨"
            )
            if not positioned:
                message += (
                    " Não consegui subir o cargo de cor; peça à equipe para ajustar sua posição."
                )
            await respond(interaction, message)

    @discord.ui.button(label="Cancelar", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.request.user_id:
            await respond(interaction, "Essa confirmação pertence a outra pessoa.")
            return
        self.stop()
        await interaction.response.edit_message(embed=embed("Compra cancelada."), view=None)


class Shop(commands.Cog):
    comprar = app_commands.Group(
        name="comprar", description="Compre itens personalizados", guild_only=True
    )

    def __init__(self, bot, container):
        self.service, self.wallet = container.shop, container.wallet
        self.bot = bot
        self.scheduler = asyncio.create_task(self._run_scheduler())

    async def _run_scheduler(self):
        await self.bot.wait_until_ready()
        await self.service.effects["apelido"].run()

    async def cog_unload(self):
        self.scheduler.cancel()
        await asyncio.gather(self.scheduler, return_exceptions=True)

    @app_commands.command(name="loja", description="Veja os itens disponíveis na loja")
    @app_commands.guild_only()
    async def shop(self, interaction: discord.Interaction):
        lines = [
            f"**{item.name}** — {item.price} moedas\n{item.description}" for item in ITEMS.values()
        ]
        await respond(
            interaction, "\n\n".join(lines) + "\n\nUse `/comprar` para escolher!", title="Loja 🛍️"
        )

    async def prepare(self, interaction, kind, value, target=None):
        try:
            value = {
                "cor": validate_color,
                "titulo": validate_role_name,
                "apelido": validate_nickname,
            }[kind](value)
        except ValueError as error:
            await respond(interaction, str(error))
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        balance = await self.wallet.balance(interaction.guild_id, interaction.user.id)
        item = ITEMS[kind]
        safe_value = discord.utils.escape_markdown(value)
        request = ShopRequest(
            interaction.guild_id,
            interaction.user.id,
            kind,
            value,
            target_id=target.id if target else None,
        )
        target_line = (
            f"Pessoa: **{discord.utils.escape_markdown(target.display_name)}**\n" if target else ""
        )
        view = PurchaseConfirmation(self.service, request)
        if balance < item.price:
            view.confirm.disabled = True
            status = f"Faltam {item.price - balance} moedas (saldo {balance}, preço {item.price})."
        else:
            status = (
                f"Saldo após a compra: **{balance - item.price} moedas**.\n\nConfirma a compra?"
            )
        view.message = await interaction.followup.send(
            embed=embed(
                f"**{item.name}**: {safe_value}\n{target_line}Preço: **{item.price} moedas**\n"
                f"Seu saldo: **{balance} moedas**\n\n{status}",
                title="Confirmar compra 🛍️",
            ),
            view=view,
            ephemeral=True,
            wait=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @comprar.command(name="cor", description="Compre ou altere seu cargo de cor")
    async def color(self, interaction: discord.Interaction, hex: str):
        await self.prepare(interaction, "cor", hex)

    @comprar.command(name="titulo", description="Compre ou altere seu cargo de título")
    async def title(self, interaction: discord.Interaction, nome: str):
        await self.prepare(interaction, "titulo", nome)

    @comprar.command(name="apelido", description="Escolha o apelido de alguém por 24 horas")
    async def nickname(
        self, interaction: discord.Interaction, usuario: discord.Member, apelido: str
    ):
        await self.prepare(interaction, "apelido", apelido, usuario)


async def setup(bot, container):
    await bot.add_cog(Shop(bot, container))
