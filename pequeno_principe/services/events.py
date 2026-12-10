from pequeno_principe.domain.events import parse_event_date
from pequeno_principe.ports.core import Clock
from pequeno_principe.ports.events import EventRepository


class EventService:
    def __init__(self, repository: EventRepository, clock: Clock, timezone):
        self.repository = repository
        self.clock = clock
        self.timezone = timezone

    async def create(self, guild_id, channel_id, creator_id, name, when, description):
        name = name.strip()
        if not name or len(name) > 100 or len(description) > 1000:
            raise ValueError("Use um nome de até 100 caracteres e uma descrição de até 1000.")
        starts_at = parse_event_date(when, self.clock.now().astimezone(self.timezone))
        return await self.repository.create(
            guild_id, channel_id, creator_id, name, description, starts_at
        )
