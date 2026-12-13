import json
from dataclasses import asdict

from pequeno_principe.domain.game_events import CollectorResult


class ChallengeCollector:
    name = "challenges"
    levels = (
        "IRON",
        "BRONZE",
        "SILVER",
        "GOLD",
        "PLATINUM",
        "EMERALD",
        "DIAMOND",
        "MASTER",
        "GRANDMASTER",
        "CHALLENGER",
    )

    def __init__(self, provider):
        self.provider = provider

    def level_changes(self, link, previous, events):
        old = {item["id"]: item for item in json.loads(previous)} if previous else {}
        return {
            (link.user_id, item.id, item.level)
            for item in events
            if item.level in self.levels
            and self.levels.index(item.level)
            > (
                self.levels.index(old[item.id]["level"])
                if item.id in old and old[item.id]["level"] in self.levels
                else -1
            )
        }

    async def collect(self, link, previous):
        current = await self.provider.achievements(link.puuid, link.platform)
        old = {item["id"]: item for item in json.loads(previous)} if previous is not None else {}
        changes = []
        for item in current:
            prior = old.get(item.id)
            if previous is None:
                continue
            level = self.levels.index(item.level) if item.level in self.levels else -1
            old_level = (
                self.levels.index(prior["level"]) if prior and prior["level"] in self.levels else -1
            )
            if (level >= self.levels.index("PLATINUM") and level > old_level) or (
                item.title and (not prior or item.title != prior["title"])
            ):
                changes.append(item)
        return CollectorResult(
            snapshot=json.dumps([asdict(item) for item in current]),
            achievements=tuple(changes),
            challenge_level_changes=frozenset(self.level_changes(link, previous, changes)),
        )


class MasteryCollector:
    name = "masteries"

    def __init__(self, provider):
        self.provider = provider

    async def collect(self, link, previous):
        current = await self.provider.masteries(link.puuid, link.platform)
        old = (
            {item["champion"]: item["level"] for item in json.loads(previous)}
            if previous is not None
            else {}
        )
        changes = tuple(
            item
            for item in current
            if previous is not None
            and item.level >= 10
            and item.level // 5 > max(old.get(item.champion, 0), 5) // 5
        )
        return CollectorResult(
            snapshot=json.dumps([asdict(item) for item in current]), masteries=changes
        )
