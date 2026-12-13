import asyncio
import logging
import random
import time

from pequeno_principe.ports.game_stats import AutoBetPollerLinks

logger = logging.getLogger(__name__)


class AutoBetPoller:
    def __init__(
        self,
        game,
        links: AutoBetPollerLinks,
        live,
        service,
        publisher,
        *,
        clock=time.time,
        sleep=asyncio.sleep,
        jitter=random.uniform,
    ):
        self.game, self.links, self.live = game, links, live
        self.service, self.publisher = service, publisher
        self.clock, self.sleep, self.jitter = clock, sleep, jitter
        self.next_cycle = 0
        self.next_match = {}
        self.refresh = {}

    async def discover(self):
        cache = {}
        for link in await self.links.all_links(self.game):
            try:
                channel = await self.links.get_channel(link.guild_id, self.game)
                if not channel:
                    continue
                if link.puuid not in cache:
                    try:
                        cache[link.puuid] = await self.live.live_game(link.puuid, link.platform)
                    except Exception:
                        cache[link.puuid] = None
                        raise
                live = cache[link.puuid]
                if not live:
                    continue
                market = await self.service.open(link, live, self.publisher.bot_id())
                if market:
                    try:
                        await self.publisher.publish(channel, market)
                    except Exception:
                        bet = await self.service.betting.repository.get(
                            market.guild_id, market.bet_id
                        )
                        await self.service.betting.transition(
                            market.guild_id, market.bet_id, bet.creator_id, False, "cancel"
                        )
                        await self.service.repository.mark_resolved(market.bet_id)
                        raise
            except Exception:
                logger.warning("Falha ao consultar ou publicar aposta automática", exc_info=True)

    async def cycle(self):
        now = self.clock()
        if now >= self.next_cycle:
            self.next_cycle = now + 180 + self.jitter(-15, 15)
            await self.discover()
        pending = [m for m in await self.service.repository.pending() if m.game == self.game]
        active = {m.bet_id for m in pending}
        self.next_match = {k: v for k, v in self.next_match.items() if k in active}
        for market in pending:
            try:
                bet = await self.service.betting.repository.get(market.guild_id, market.bet_id)
                if not bet.message_id:
                    if bet.status in ("open", "closed"):
                        await self.service.betting.transition(
                            market.guild_id, market.bet_id, bet.creator_id, False, "cancel"
                        )
                    await self.service.repository.mark_resolved(market.bet_id)
                    continue
                if now >= market.closes_at and bet.status == "open":
                    await self.service.betting.transition(
                        market.guild_id, market.bet_id, bet.creator_id, False, "close"
                    )
                    self.refresh[market.bet_id] = market
                    try:
                        await self.publisher.refresh(market)
                        self.refresh.pop(market.bet_id, None)
                    except Exception:
                        logger.warning("Falha ao atualizar aposta encerrada", exc_info=True)
                if now >= market.closes_at and now >= self.next_match.get(market.bet_id, 0):
                    self.next_match[market.bet_id] = now + 300
                    await self.service.process(market)
                    self.refresh[market.bet_id] = market
            except Exception:
                logger.warning("Falha ao processar aposta automática", exc_info=True)
        for market in list(self.refresh.values()):
            try:
                await self.publisher.refresh(market)
                self.refresh.pop(market.bet_id, None)
            except Exception:
                logger.warning("Falha ao atualizar aposta automática", exc_info=True)
        deadlines = [self.next_cycle]
        for market in pending:
            if market.closes_at > now:
                deadlines.append(market.closes_at)
            elif market.bet_id in self.next_match:
                deadlines.append(self.next_match[market.bet_id])
            else:
                deadlines.append(now + 60)
        return max(1, min(deadlines) - self.clock())

    async def run(self):
        while True:
            try:
                delay = await self.cycle()
            except Exception:
                logger.warning("Falha no ciclo de apostas automáticas", exc_info=True)
                delay = 60
            await self.sleep(delay)
