import discord

from pequeno_principe.domain.game_stats import Queue


class TftPresenter:
    channel_key = "tft"
    matches_title = "♟️ Ranqueadas de TFT"

    def __init__(self, names):
        self.names = names

    def match_name(self, match):
        labels = {
            Queue.RANKED_TFT: "Ranqueada",
            Queue.RANKED_TFT_DOUBLE_UP: "Duplas",
            Queue.RANKED_TFT_TURBO: "Hiperrenovação",
        }
        return f"{labels.get(match.queue, 'Partida')} · {match.match_id}"[:256]

    def result_line(self, result):
        return f"{result.placement}º · {discord.utils.escape_markdown(result.link.name)[:100]}" + (
            f" · {result.points_change:+} PdL" if result.points_change is not None else ""
        )

    async def winner(self, result):
        traits = [await self.names.resolve("trait", t.name) for t in result.traits[:5]]
        units = [await self.names.resolve("unit", u.name) for u in result.three_star_units[:10]]
        return (
            f"**{discord.utils.escape_markdown(result.link.name)[:100]}** · "
            f"nível {result.level or '?'}\n"
            f"Composição: {', '.join(traits) or '—'}\n"
            f"3★: {', '.join(units) or '—'}"
        )
