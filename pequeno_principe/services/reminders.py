from pequeno_principe.domain.reminders import parse_duration
from pequeno_principe.ports.core import Clock
from pequeno_principe.ports.reminders import ReminderRepository


class ReminderService:
    def __init__(self, repository: ReminderRepository, clock: Clock):
        self.repository = repository
        self.clock = clock

    async def create(self, guild_id, channel_id, user_id, duration, text):
        text = text.strip()
        if not text or len(text) > 500:
            raise ValueError("Escreva um lembrete de 1 a 500 caracteres.")
        due_at = self.clock.now() + parse_duration(duration)
        return await self.repository.create(guild_id, channel_id, user_id, text, due_at, 20)

    async def list_reminders(self, guild_id, user_id):
        return await self.repository.list(guild_id, user_id)

    async def cancel_reminder(self, guild_id, user_id, reminder_id):
        return await self.repository.cancel(guild_id, user_id, reminder_id)

    async def next_due_reminder(self):
        return await self.repository.next_due()

    async def due_reminders(self, now):
        return await self.repository.due(now)

    async def retry_reminder(self, guild_id, reminder_id, retry_at, limit):
        return await self.repository.retry(guild_id, reminder_id, retry_at, limit)
