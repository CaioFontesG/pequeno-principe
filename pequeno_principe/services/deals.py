import logging
from collections import defaultdict
from datetime import timedelta

from pequeno_principe.domain.deals import match_deal, renewed, title_key, top_deals
from pequeno_principe.services.achievement_logging import AchievementWarnings

logger = logging.getLogger(__name__)


class DealsService:
    def __init__(self, providers, repository, following, clock):
        self.providers, self.repository, self.following, self.clock = (
            providers,
            repository,
            following,
            clock,
        )
        self.hold = None
        self.warnings = AchievementWarnings()

    async def set_alerts(self, guild, user, enabled: bool):
        await self.repository.set_alerts(guild, user, enabled)

    async def next_due(self):
        checked = await self.repository.checked_at()
        due = checked + timedelta(days=1) if checked else self.clock.now()
        return max(due, self.hold) if self.hold else due

    def _warn(self, platform, stage, exc):
        self.warnings.log(logger, logging.WARNING, platform, stage, exc)

    async def run(self, publisher):
        now = self.clock.now()
        self.hold = now + timedelta(hours=1)
        try:
            guilds = await publisher.deal_guilds()
            if not guilds:
                return
            await self.repository.check(now)
            available = {}
            for provider in self.providers:
                try:
                    available[provider.platform] = await provider.deals()
                except Exception as exc:
                    self._warn(provider.platform, "deals", exc)

            for guild in guilds:
                try:
                    tops = {platform: top_deals(deals, 10) for platform, deals in available.items()}
                    selected = {}
                    for platform, top in tops.items():
                        ids = [deal.product_id for deal in top]
                        if renewed(ids, await self.repository.digest(guild, platform)):
                            selected[platform] = top
                    if selected:
                        limit = 5 if len(selected) > 1 else 10
                        if await publisher.publish_deals(
                            guild, {p: d[:limit] for p, d in selected.items()}
                        ):
                            for platform, top in selected.items():
                                await self.repository.save_digest(
                                    guild, platform, [d.product_id for d in top], now
                                )
                except Exception as exc:
                    self._warn(str(guild), "publish", exc)

            followed = {}
            for guild in guilds:
                try:
                    followed[guild] = [
                        (key, name)
                        for key, name, count in await self.following.list_followed_games(guild)
                        if count > 0
                    ]
                except Exception as exc:
                    self._warn(str(guild), "following", exc)
            finds = 0
            for provider in self.providers:
                if (
                    provider.platform not in available
                    or not callable(getattr(provider, "find", None))
                    or not callable(getattr(provider, "prices", None))
                ):
                    continue
                products = {}
                failed = False
                for _, name in dict.fromkeys(item for games in followed.values() for item in games):
                    key = title_key(name)
                    cached = await self.repository.title(provider.platform, key)
                    if cached is None and finds < 40 and not failed:
                        finds += 1
                        try:
                            cached = await provider.find(name)
                        except Exception as exc:
                            self._warn(provider.platform, "find", exc)
                            failed = True
                            continue
                        await self.repository.save_title(provider.platform, key, cached, now)
                    if cached and cached[0] and cached[1]:
                        products[cached[0]] = cached[1]
                if products:
                    try:
                        extra = await provider.prices(products)
                        combined = {d.product_id: d for d in available[provider.platform]}
                        combined.update({d.product_id: d for d in extra})
                        available[provider.platform] = list(combined.values())
                    except Exception as exc:
                        self._warn(provider.platform, "prices", exc)

            pending = defaultdict(dict)
            for guild, games in followed.items():
                try:
                    for key, name in games:
                        followers = await self.following.list_followers(guild, key)
                        for platform, deals in available.items():
                            deal = match_deal(name, deals)
                            if deal:
                                deal_key = f"{deal.product_id}:{deal.price}"
                                for user in followers:
                                    if await self.repository.can_alert(
                                        guild, user, platform, deal_key
                                    ):
                                        pending[user][(guild, platform, deal_key)] = (guild, deal)
                except Exception as exc:
                    self._warn(str(guild), "alerts", exc)
            for user, items in pending.items():
                try:
                    entries = list(items.values())
                    if await publisher.alert_user(user, entries):
                        await self.repository.save_alerts(user, entries, now)
                except Exception as exc:
                    self._warn(str(user), "alert", exc)
        finally:
            self.hold = max(self.hold, self.clock.now() + timedelta(hours=1))
