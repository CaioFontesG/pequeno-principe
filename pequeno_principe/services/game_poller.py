import asyncio
import logging
import random
from collections import Counter, defaultdict
from dataclasses import replace

from pequeno_principe.domain.game_events import SnapshotDiff
from pequeno_principe.ports.game_events import GameCollector
from pequeno_principe.ports.game_stats import (
    GamePollerRepository,
    GameRateLimited,
    GameUnauthorized,
)
from pequeno_principe.services.game_events import tft_three_star_events

logger = logging.getLogger(__name__)


class GamePoller:
    def __init__(
        self,
        game,
        queues,
        ranks,
        history,
        repository: GamePollerRepository,
        engine,
        publisher,
        *,
        collectors: tuple[GameCollector, ...] = (),
        sleep=asyncio.sleep,
        jitter=random.uniform,
        tft_catalog=None,
    ):
        self.game = game
        self.queues = tuple(queues)
        self.ranks = ranks
        self.history = history
        self.repository = repository
        self.engine = engine
        self.publisher = publisher
        self.collectors = tuple(collectors)
        self.sleep = sleep
        self.jitter = jitter
        self.tft_catalog = tft_catalog

    async def cycle(self):
        guilds = defaultdict(list)
        for link in await self.repository.all_links(self.game):
            guilds[link.guild_id].append(link)
        cache = {}
        for guild, links in guilds.items():
            diffs, pending, collected, collector_pending = [], [], [], []
            for link in links:
                for collector in self.collectors:
                    try:
                        previous = await self.repository.get_collector_snapshot(
                            link, collector.name
                        )
                        result = await collector.collect(link, previous)
                        if previous is None:
                            await self.repository.save_collector_snapshot(
                                link, collector.name, result.snapshot
                            )
                        else:
                            collected.append((link, result))
                            collector_pending.append((link, collector.name, result.snapshot))
                    except GameUnauthorized:
                        logger.error("chave da API recusada")
                    except GameRateLimited:
                        logger.warning("Limite de consultas do coletor atingido")
                    except Exception:
                        logger.warning("Falha ao consultar coletor de jogo", exc_info=True)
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
                    for mid in new_ids:
                        if mid not in cache:
                            cache[mid] = await self.history.match(mid, link.platform)
                        matches.append(cache[mid])
                    counts = dict(Counter(m.queue for m in matches if m.queue is not None))
                    diffs.append(SnapshotDiff(link, previous, current, tuple(matches), counts))
                    pending.append((link, current, new_ids))
                except GameUnauthorized:
                    logger.error("chave da API recusada")
                    return
                except GameRateLimited:
                    return
                except Exception:
                    logger.warning("Falha ao consultar vínculo de jogo", exc_info=True)
            current_links = {}
            for link in links:
                current = await self.repository.get_link(link.guild_id, link.user_id, link.game)
                current_links[link] = bool(
                    current and (current.puuid, current.platform) == (link.puuid, link.platform)
                )
            diffs = [diff for diff in diffs if current_links[diff.link]]
            pending = [item for item in pending if current_links[item[0]]]
            collector_pending = [item for item in collector_pending if current_links[item[0]]]
            collected = [(link, result) for link, result in collected if current_links[link]]
            if not pending and not collector_pending:
                continue
            try:
                batch = self.engine.diff(tuple(diffs))
                if self.game == "tft" and self.tft_catalog is not None:
                    batch = replace(
                        batch,
                        tft_events=await tft_three_star_events(
                            diffs, frozenset(self.queues), self.tft_catalog
                        ),
                    )
                batch = replace(
                    batch,
                    achievements=tuple(
                        (link, result.achievements)
                        for link, result in collected
                        if result.achievements
                    ),
                    masteries=tuple(
                        (link, result.masteries) for link, result in collected if result.masteries
                    ),
                    challenge_level_changes=frozenset(
                        change
                        for _, result in collected
                        for change in result.challenge_level_changes
                    ),
                )
                await self.publisher.publish(guild, self.game, batch)
            except GameUnauthorized:
                logger.error("chave da API recusada")
                return
            except GameRateLimited:
                return
            except Exception:
                logger.warning("Falha ao publicar eventos de jogo", exc_info=True)
                continue
            updates = dict(batch.snapshot_updates)
            for link, current, ids in pending:
                await self.repository.save_snapshot(link, current, ids, updates.get(link))
            for link, name, snapshot in collector_pending:
                await self.repository.save_collector_snapshot(link, name, snapshot)
            await self.repository.clear_deliveries(guild, self.game)

    async def run(self):
        while True:
            try:
                await self.cycle()
            except Exception:
                logger.exception("Falha no ciclo de jogos")
            await self.sleep(600 + self.jitter(0, 60))
