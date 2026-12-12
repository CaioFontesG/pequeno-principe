import time

from pequeno_principe.domain.auto_betting import AutoBet
from pequeno_principe.domain.game_stats import LolParticipant, Participant
from pequeno_principe.ports.auto_betting import AutoBetRepository
from pequeno_principe.ports.game_stats import (
    GameNotFound,
    GameSourceError,
    GameStatsRepository,
    MatchHistoryProvider,
)
from pequeno_principe.services.betting import BettingService


class AutoBetService:
    def __init__(
        self,
        repository: AutoBetRepository,
        betting: BettingService,
        links: GameStatsRepository,
        matches: MatchHistoryProvider,
        *,
        clock=time.time,
        window=300,
        give_up=21600,
    ):
        self.repository, self.betting, self.links, self.matches = (
            repository,
            betting,
            links,
            matches,
        )
        self.clock, self.window, self.give_up = clock, window, give_up

    async def open(self, link, live, bot_id):
        now = self.clock()
        if (
            link.game not in ("lol", "tft")
            or not live.id
            or not live.started_at
            or live.started_at > now
            or now >= live.started_at + self.window
        ):
            return None
        allowed = (420, 440) if link.game == "lol" else (1100, 1130, 1160)
        if live.queue_id not in allowed:
            return None
        participants = {p.puuid for p in live.participants}
        linked = await self.links.list_links(link.guild_id, link.game)
        players = {item.user_id for item in linked if item.puuid in participants}
        players.add(link.user_id)
        market = AutoBet(
            0,
            link.guild_id,
            link.game,
            link.user_id,
            link.puuid,
            link.platform,
            f"{link.platform.upper()}_{live.id}",
            live.started_at + self.window,
            live.started_at + self.give_up,
        )
        question = f"{link.name} ganha?" if link.game == "lol" else f"{link.name} fica no top 4?"
        return await self.repository.create(market, bot_id, question, players)

    async def process(self, market):
        try:
            await self._process(market)
        except ValueError:
            # Another worker may have completed the transition while this one waited.
            bet = await self.betting.repository.get(market.guild_id, market.bet_id)
            if bet.status not in ("open", "closed"):
                await self.repository.mark_resolved(market.bet_id)
            elif bet.status == "closed":
                await self._process(market)
            else:
                raise

    async def _process(self, market):
        bet = await self.betting.repository.get(market.guild_id, market.bet_id)
        if bet.status not in ("open", "closed"):
            await self.repository.mark_resolved(market.bet_id)
            return
        now = self.clock()
        if now < market.closes_at:
            return
        if bet.status == "open":
            await self.betting.transition(
                market.guild_id, market.bet_id, bet.creator_id, False, "close"
            )
        try:
            match = await self.matches.match(market.match_id, market.platform)
        except GameNotFound:
            match = None
        except GameSourceError:
            if now < market.give_up_at:
                raise
            match = None
        target = (
            next((p for p in match.participants if p.puuid == market.puuid), None)
            if match
            else None
        )
        action = None
        if market.game == "lol" and isinstance(target, LolParticipant):
            action = "cancel" if target.duration <= 300 else ("0" if target.win else "1")
        elif (
            market.game == "tft"
            and isinstance(target, Participant)
            and target.placement is not None
        ):
            action = "0" if target.placement <= 4 else "1"
        if action is None and now >= market.give_up_at:
            action = "cancel"
        if action is not None:
            await self.betting.transition(
                market.guild_id, market.bet_id, bet.creator_id, False, action
            )
            await self.repository.mark_resolved(market.bet_id)

    async def process_pending(self):
        for market in await self.repository.pending():
            await self.process(market)
