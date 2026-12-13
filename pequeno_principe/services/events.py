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

    async def get_event(self, guild_id, event_id):
        return await self.repository.get(guild_id, event_id)

    async def list_events(self, guild_id):
        return await self.repository.list(guild_id)

    async def set_event_message(self, guild_id, event_id, message_id):
        return await self.repository.set_message(guild_id, event_id, message_id)

    async def cancel_event(self, guild_id, event_id, user_id, manager):
        return await self.repository.cancel(guild_id, event_id, user_id, manager)

    async def respond_to_event(self, guild_id, event_id, user_id, response, now):
        return await self.repository.respond(guild_id, event_id, user_id, response, now)

    async def get_event_responses(self, guild_id, event_id):
        return await self.repository.responses(guild_id, event_id)

    async def next_due_event(self):
        return await self.repository.next_due()

    async def due_events(self, now):
        return await self.repository.due(now)

    async def get_reminder_batches(self, guild_id, event_id):
        return await self.repository.reminder_batches(guild_id, event_id)

    async def mark_reminder_batch_delivered(self, guild_id, event_id, number):
        return await self.repository.mark_batch_delivered(guild_id, event_id, number)

    async def defer_event_reminder(self, guild_id, event_id, retry_at, abandoned=False):
        return await self.repository.defer_reminder(guild_id, event_id, retry_at, abandoned)

    async def mark_event_reminded(self, guild_id, event_id):
        return await self.repository.mark_reminded(guild_id, event_id)

    async def close_event(self, guild_id, event_id):
        return await self.repository.close(guild_id, event_id)
