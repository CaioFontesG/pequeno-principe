import discord


def embed(message: str, *, title: str = "Pequeno Príncipe") -> discord.Embed:
    return discord.Embed(title=title, description=message, color=discord.Color.gold())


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
