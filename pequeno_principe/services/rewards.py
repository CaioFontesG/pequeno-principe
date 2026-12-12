from collections.abc import Iterable
from zoneinfo import ZoneInfo

from pequeno_principe.domain.rewards import DAILY_CAP, RewardClaim
from pequeno_principe.ports.core import Clock
from pequeno_principe.ports.rewards import RewardRepository


class RewardService:
    def __init__(
        self, repository: RewardRepository, clock: Clock, timezone: ZoneInfo, cap: int = DAILY_CAP
    ):
        self.repository, self.clock, self.timezone, self.cap = repository, clock, timezone, cap

    async def award(self, claims: Iterable[RewardClaim]) -> dict[tuple[str, int, str], int]:
        day = self.clock.now().astimezone(self.timezone).date().isoformat()
        results = {}
        errors = []
        for claim in claims:
            try:
                results[(claim.source, claim.user_id, claim.key)] = await self.repository.award(
                    claim, day, self.cap
                )
            except Exception as error:
                errors.append(error)
        if errors:
            raise ExceptionGroup("Falha ao conceder recompensas", errors)
        return results

    async def history(self, guild_id: int, user_id: int, limit: int = 15):
        return await self.repository.history(guild_id, user_id, limit)
