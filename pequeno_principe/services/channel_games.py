import time

from pequeno_principe.domain.channel_game import ChannelGame


class ChannelGames:
    def __init__(self, limit=1024):
        self.limit = limit
        self.games: dict[tuple[int, int], tuple[float, ChannelGame]] = {}

    def start(self, guild_id: int, channel_id: int, game: ChannelGame, duration: float) -> bool:
        now = time.monotonic()
        for key, (deadline, old) in list(self.games.items()):
            if deadline <= now:
                old.finish()
                del self.games[key]
        key = (guild_id, channel_id)
        if key in self.games or len(self.games) >= self.limit:
            return False
        game.start()
        self.games[key] = (now + duration, game)
        return True

    def finish(self, guild_id: int, channel_id: int, game: ChannelGame):
        key = (guild_id, channel_id)
        if key in self.games and self.games[key][1] is game:
            del self.games[key]
        return game.finish()

    def get(self, guild_id: int, channel_id: int):
        key = (guild_id, channel_id)
        entry = self.games.get(key)
        if entry and entry[0] <= time.monotonic():
            self.finish(guild_id, channel_id, entry[1])
            return None
        return entry[1] if entry else None

    def touch(self, guild_id: int, channel_id: int, game: ChannelGame, duration: float):
        key = (guild_id, channel_id)
        if self.get(guild_id, channel_id) is game:
            self.games[key] = (time.monotonic() + duration, game)

    def deadline(self, guild_id: int, channel_id: int, game: ChannelGame):
        entry = self.games.get((guild_id, channel_id))
        return entry[0] if entry and entry[1] is game else None
