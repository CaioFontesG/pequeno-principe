from collections import OrderedDict

from pequeno_principe.domain.fun_extra import matches
from pequeno_principe.ports.fun_extra import FunExtraRepository


class FunExtraService:
    def __init__(self, repository: FunExtraRepository, timezone, clock, random):
        self.repository, self.timezone = repository, timezone
        self.clock, self.random = clock, random
        self.game_cooldowns = OrderedDict()
        self.cache = OrderedDict()
        self.cooldowns = OrderedDict()

    async def list(self, guild_id):
        now = self.clock.now().timestamp()
        cached = self.cache.get(guild_id)
        if cached and now - cached[0] < 300:
            self.cache.move_to_end(guild_id)
            return cached[1]
        values = await self.repository.list_triggers(guild_id)
        self.cache[guild_id] = (now, values)
        self.cache.move_to_end(guild_id)
        if len(self.cache) > 256:
            self.cache.popitem(last=False)
        return values

    async def add(self, guild_id, trigger, response):
        trigger, response = trigger.strip(), response.strip()
        if not 1 <= len(trigger) <= 80 or not 1 <= len(response) <= 1000:
            raise ValueError("Use gatilho de até 80 e resposta de até 1000 caracteres.")
        result = await self.repository.add_trigger(guild_id, trigger, response)
        self.cache.pop(guild_id, None)
        return result

    async def remove(self, guild_id, trigger):
        result = await self.repository.remove_trigger(guild_id, trigger)
        self.cache.pop(guild_id, None)
        return result

    async def response(self, guild_id, channel_id, content):
        now = self.clock.now().timestamp()
        for trigger, response in await self.list(guild_id):
            key = (guild_id, channel_id, trigger)
            if matches(trigger, content) and now - self.cooldowns.get(key, -100) >= 30:
                self.cooldowns[key] = now
                self.cooldowns.move_to_end(key)
                if len(self.cooldowns) > 4096:
                    self.cooldowns.popitem(last=False)
                return response
        return None

    async def reward(self, guild_id, user_id):
        now = self.clock.now()
        return await self.repository.reward(
            guild_id,
            user_id,
            now.astimezone(self.timezone).date().isoformat(),
            int(now.timestamp()),
        )

    def start_game(self, guild_id, channel_id, user_id):
        now = self.clock.now().timestamp()
        keys = ((guild_id, "user", user_id), (guild_id, "channel", channel_id))
        for key, timestamp in list(self.game_cooldowns.items()):
            if now - timestamp >= 30:
                del self.game_cooldowns[key]
        if any(now - self.game_cooldowns.get(key, float("-inf")) < 30 for key in keys):
            return False
        if len(self.game_cooldowns) + sum(key not in self.game_cooldowns for key in keys) > 4096:
            return False
        for key in keys:
            self.game_cooldowns[key] = now
            self.game_cooldowns.move_to_end(key)
        return True
