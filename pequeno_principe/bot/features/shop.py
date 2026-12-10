import logging

import discord
from discord import app_commands
from discord.ext import commands

from pequeno_principe.bot.responses import embed, respond
from pequeno_principe.domain.shop import ITEMS, validate_color, validate_role_name
from pequeno_principe.domain.wallet import InsufficientFunds
from pequeno_principe.ports.shop import ShopRequest

logger = logging.getLogger(__name__)


class PurchaseConfirmation(discord.ui.View):
    def __init__(self, service, request):
        super().__init__(timeout=120)
        self.service, self.request = service, request
        self.claimed = False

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
        except Exception:
            logger.exception("Falha na compra de cargo")
            await respond(
                interaction, "Não consegui concluir a compra. Se houve cobrança, ela foi estornada."
            )
        else:
            message = "Compra concluída! Seu cargo está pronto. ✨"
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
        name="comprar", description="Compre cargos personalizados", guild_only=True
    )

    def __init__(self, bot, container):
        self.service, self.wallet = container.shop, container.wallet

    @app_commands.command(name="loja", description="Veja os itens disponíveis na loja")
    @app_commands.guild_only()
    async def shop(self, interaction: discord.Interaction):
        lines = [
            f"**{item.name}** — {item.price} moedas\n{item.description}" for item in ITEMS.values()
        ]
        await respond(
            interaction, "\n\n".join(lines) + "\n\nUse `/comprar` para escolher!", title="Loja 🛍️"
        )

    async def prepare(self, interaction, kind, value):
        try:
            value = validate_color(value) if kind == "cor" else validate_role_name(value)
        except ValueError as error:
            await respond(interaction, str(error))
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        balance = await self.wallet.balance(interaction.guild_id, interaction.user.id)
        item = ITEMS[kind]
        safe_value = discord.utils.escape_markdown(value)
        request = ShopRequest(interaction.guild_id, interaction.user.id, kind, value)
        await interaction.followup.send(
            embed=embed(
                f"**{item.name}**: {safe_value}\nPreço: **{item.price} moedas**\n"
                f"Seu saldo: **{balance} moedas**\n\nConfirma a compra?",
                title="Confirmar compra 🛍️",
            ),
            view=PurchaseConfirmation(self.service, request),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @comprar.command(name="cor", description="Compre ou altere seu cargo de cor")
    async def color(self, interaction: discord.Interaction, hex: str):
        await self.prepare(interaction, "cor", hex)

    @comprar.command(name="titulo", description="Compre ou altere seu cargo de título")
    async def title(self, interaction: discord.Interaction, nome: str):
        await self.prepare(interaction, "titulo", nome)


async def setup(bot, container):
    await bot.add_cog(Shop(bot, container))
