import asyncio
import logging
from collections import defaultdict
from datetime import timedelta

from pequeno_principe.ports.clash import ClashLinks, ClashProvider, ClashPublisher, ClashRepository

log = logging.getLogger(__name__)


class ClashPoller:
    def __init__(
        self,
        provider: ClashProvider,
        links: ClashLinks,
        repository: ClashRepository,
        publisher: ClashPublisher,
        clock,
    ):
        self.provider, self.links, self.repository = provider, links, repository
        self.publisher, self.clock = publisher, clock

    async def tick(self):
        now = self.clock.now()
        links = await self.links.all_links("lol")
        platforms = {link.platform for link in links}
        tournaments = {}
        for platform in platforms:
            try:
                tournaments[platform] = [
                    t
                    for t in await self.provider.clash_tournaments(platform)
                    if now <= t.starts_at <= now + timedelta(days=7)
                ]
            except Exception:
                log.exception("Falha ao consultar torneios Clash em %s", platform)
        guilds = defaultdict(list)
        for link in links:
            guilds[link.guild_id].append(link)
        for guild, members in guilds.items():
            try:
                candidates = {}
                for link in members:
                    for tournament in tournaments.get(link.platform, ()):
                        candidates.setdefault(tournament.id, tournament)
                for tournament in candidates.values():
                    if await self.repository.delivered(guild, tournament.id):
                        continue
                    matched = []
                    for link in members:
                        if not any(
                            t.id == tournament.id for t in tournaments.get(link.platform, ())
                        ):
                            continue
                        for team_id in await self.provider.clash_players(link.puuid, link.platform):
                            team = await self.provider.clash_team(team_id, link.platform)
                            if team.tournament_id == tournament.id:
                                matched.append(link)
                                break
                    users = []
                    for link in matched:
                        current = await self.links.get_link(guild, link.user_id, link.game)
                        if current and (current.puuid, current.platform) == (
                            link.puuid,
                            link.platform,
                        ):
                            users.append(link.user_id)
                    if await self.publisher.publish_clash(guild, tournament, users):
                        await self.repository.mark_delivered(guild, tournament.id)
            except Exception:
                log.exception("Falha ao publicar Clash no servidor %s", guild)

    async def run(self):
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("Falha no ciclo Clash")
            await asyncio.sleep(86400)
