import asyncio
import logging
import random
from collections import Counter, defaultdict

from pequeno_principe.domain.game_events import SnapshotDiff
from pequeno_principe.ports.game_stats import GameRateLimited, GameUnauthorized

logger = logging.getLogger(__name__)


class GamePoller:
    def __init__(
        self,
        game,
        queues,
        ranks,
        history,
        repository,
        engine,
        publisher,
        *,
        sleep=asyncio.sleep,
        jitter=random.uniform,
    ):
        self.game = game
        self.queues = tuple(queues)
        self.ranks = ranks
        self.history = history
        self.repository = repository
        self.engine = engine
        self.publisher = publisher
        self.sleep = sleep
        self.jitter = jitter

    async def cycle(self):
        guilds = defaultdict(list)
        for link in await self.repository.all_links(self.game):
            guilds[link.guild_id].append(link)
        cache = {}
        for guild, links in guilds.items():
            diffs, pending = [], []
            for link in links:
                try:
                    current = await self.ranks.ranks(link.puuid, link.platform)
                    ids = list(
                        dict.fromkeys(await self.history.match_ids(link.puuid, link.platform))
                    )
                    if not await self.repository.is_baselined(link):
                        await self.repository.save_snapshot(link, current, ids)
                        continue
                    previous = {}
                    for queue in self.queues:
                        rank = await self.repository.get_rank(link, queue)
                        if rank is not None:
                            previous[queue] = rank
                    new_ids = [
                        mid
                        for mid in ids
                        if not await self.repository.was_match_processed(link, mid)
                    ]
                    matches = []
                    for mid in new_ids[:5]:
                        if mid not in cache:
                            cache[mid] = await self.history.match(mid, link.platform)
                        matches.append(cache[mid])
                    counts = (
                        dict(Counter(m.queue for m in matches if m.queue is not None))
                        if len(new_ids) <= 5
                        else None
                    )
                    diffs.append(SnapshotDiff(link, previous, current, tuple(matches), counts))
                    pending.append((link, current, new_ids))
                except GameUnauthorized:
                    logger.error("chave da API recusada")
                    return
                except GameRateLimited:
                    return
                except Exception:
                    logger.warning("Falha ao consultar vínculo de jogo", exc_info=True)
            if not pending:
                continue
            try:
                await self.publisher.publish(guild, self.game, self.engine.diff(tuple(diffs)))
            except GameUnauthorized:
                logger.error("chave da API recusada")
                return
            except GameRateLimited:
                return
            except Exception:
                logger.warning("Falha ao publicar eventos de jogo", exc_info=True)
                continue
            for link, current, ids in pending:
                await self.repository.save_snapshot(link, current, ids)

    async def run(self):
        while True:
            try:
                await self.cycle()
            except Exception:
                logger.exception("Falha no ciclo de jogos")
            await self.sleep(600 + self.jitter(0, 60))
