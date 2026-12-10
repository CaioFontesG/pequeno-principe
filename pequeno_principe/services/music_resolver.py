from pequeno_principe.domain.music_links import LinkKind, classify
from pequeno_principe.ports.music import SpotifyLookup, TrackResolver


class MusicResolver:
    def __init__(self, resolver: TrackResolver, spotify: SpotifyLookup):
        self.resolver, self.spotify = resolver, spotify

    async def search(self, query, limit=10):
        return await self.resolver.search(query, limit)

    async def resolve(self, query, requester_id):
        if classify(query) == LinkKind.SPOTIFY_TRACK:
            query = await self.spotify.query(query)
        return await self.resolver.resolve(query, requester_id)

    async def stream_url(self, track):
        return await self.resolver.stream_url(track)
