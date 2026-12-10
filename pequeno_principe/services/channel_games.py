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
