import discord

from pequeno_principe.bot.card_theme import ERROR, WARNING, truncate
from pequeno_principe.domain.cards import Card


def notice_card(message: str, *, title: str, warning: bool = False) -> Card:
    """Create a bounded, consistent interaction error or warning card."""
    return Card(
        title=truncate(title, 256),
        description=truncate(message, 4096),
        color=WARNING if warning else ERROR,
        footer="Pequeno Príncipe",
    )


def render_card(card: Card) -> discord.Embed:
    result = embed(card.description, title=card.title, color=card.color, footer=card.footer)
    if card.url:
        result.url = card.url
    if card.image_url:
        result.set_thumbnail(url=card.image_url)
    if card.hero_url:
        result.set_image(url=card.hero_url)
    if card.author:
        result.set_author(name=card.author.name, icon_url=card.author.icon_url)
    if card.timestamp is not None:
        result.timestamp = card.timestamp
    for name, value, inline in card.fields:
        result.add_field(name=name, value=value, inline=inline)
    return result


def render_card_group(card: Card) -> list[discord.Embed]:
    result = [render_card(card)]
    for url in card.extra_image_urls:
        extra = discord.Embed(url=card.url)
        extra.set_image(url=url)
        result.append(extra)
    return result


def embed(
    message: str, *, title: str = "Pequeno Príncipe", color: int | None = None, footer: str = ""
) -> discord.Embed:
    result = discord.Embed(
        title=title, description=message, color=color if color is not None else discord.Color.gold()
    )
    if footer:
        result.set_footer(text=footer)
    return result


async def respond(
    interaction: discord.Interaction,
    message: str,
    *,
    ephemeral: bool = True,
    title: str = "Pequeno Príncipe",
) -> None:
    if interaction.is_expired():
        return
    try:
        if interaction.response.is_done():
            await interaction.followup.send(
                embed=embed(message, title=title),
                ephemeral=ephemeral,
                allowed_mentions=discord.AllowedMentions.none(),
            )
        else:
            await interaction.response.send_message(
                embed=embed(message, title=title),
                ephemeral=ephemeral,
                allowed_mentions=discord.AllowedMentions.none(),
            )
    except discord.NotFound, discord.HTTPException:
        return


async def respond_card(
    interaction: discord.Interaction, card: Card, *, ephemeral: bool = True
) -> None:
    if interaction.is_expired():
        return
    try:
        sender = (
            interaction.followup.send
            if interaction.response.is_done()
            else interaction.response.send_message
        )
        await sender(
            embed=render_card(card),
            ephemeral=ephemeral,
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.NotFound, discord.HTTPException:
        return
