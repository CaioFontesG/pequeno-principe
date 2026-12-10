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
