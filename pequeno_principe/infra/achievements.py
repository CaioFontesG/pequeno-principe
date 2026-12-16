import json
from dataclasses import asdict
from datetime import UTC, datetime

from pequeno_principe.domain.achievements import (
    AchievementEvent,
    AchievementKind,
    GameProgress,
    LinkedPlayer,
)
from pequeno_principe.domain.game_pass import GamePassGame
from pequeno_principe.infra.database import Database


def _key(player):
    return player.guild_id, player.user_id, player.platform


def _time(value):
    return value.astimezone(UTC).isoformat() if value else None


class SQLiteAchievements:
    def __init__(self, database: Database):
        self._database = database

    async def _current(self, db, player):
        async with db.execute(
            "SELECT 1 FROM achievement_links WHERE guild_id=? AND user_id=? AND platform=? "
            "AND player_id=? AND linked_at=?",
            (*_key(player), player.player_id, _time(player.linked_at)),
        ) as cursor:
            return await cursor.fetchone() is not None

    async def save_link(self, player):
        async with self._database.transaction() as db:
            await db.execute(
                "UPDATE achievement_events SET name=NULL,title_name=NULL,delivered=1 "
                "WHERE guild_id=? AND user_id=? AND platform=?",
                _key(player),
            )
            await db.execute(
                "DELETE FROM achievement_links WHERE guild_id=? AND user_id=? AND platform=?",
                _key(player),
            )
            await db.execute(
                "INSERT INTO achievement_links "
                "(guild_id,user_id,platform,player_id,name,linked_at) "
                "VALUES (?,?,?,?,?,?)",
                (*_key(player), player.player_id, player.name, _time(player.linked_at)),
            )

    async def delete_link(self, guild_id, user_id, platform):
        key = (guild_id, user_id, platform)
        async with self._database.transaction() as db:
            await db.execute(
                "UPDATE achievement_events SET name=NULL,title_name=NULL,delivered=1 "
                "WHERE guild_id=? AND user_id=? AND platform=?",
                key,
            )
            cursor = await db.execute(
                "DELETE FROM achievement_links WHERE guild_id=? AND user_id=? AND platform=?", key
            )
            return cursor.rowcount > 0

    async def get_link(self, guild_id, user_id, platform):
        async with (
            self._database.connection() as db,
            db.execute(
                "SELECT guild_id,user_id,platform,player_id,name,linked_at "
                "FROM achievement_links WHERE guild_id=? AND user_id=? AND platform=?",
                (guild_id, user_id, platform),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return LinkedPlayer(*row[:5], datetime.fromisoformat(row[5])) if row else None

    async def links(self, platform):
        async with self._database.connection() as db:  # noqa: SIM117
            async with db.execute(
                "SELECT guild_id,user_id,platform,player_id,name,linked_at "
                "FROM achievement_links WHERE platform=?",
                (platform,),
            ) as cursor:
                rows = await cursor.fetchall()
        return [LinkedPlayer(*r[:5], datetime.fromisoformat(r[5])) for r in rows]

    async def state(self, player):
        async with self._database.connection() as db:  # noqa: SIM117
            async with db.execute(
                "SELECT baselined,privacy_blocked,score FROM achievement_links "
                "WHERE guild_id=? AND user_id=? AND platform=?",
                _key(player),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            raise LookupError("Vínculo não encontrado")
        return bool(row[0]), bool(row[1]), row[2]

    async def set_state(self, player, baselined, privacy, score):
        async with self._database.transaction() as db:
            if not await self._current(db, player):
                return
            await db.execute(
                "UPDATE achievement_links SET baselined=?,privacy_blocked=?,score=? "
                "WHERE guild_id=? AND user_id=? AND platform=?",
                (int(baselined), int(privacy), score, *_key(player)),
            )

    async def titles(self, player):
        async with self._database.connection() as db:  # noqa: SIM117
            async with db.execute(
                "SELECT title_id,name,unlocked,score,completed,last_played FROM achievement_titles "
                "WHERE guild_id=? AND user_id=? AND platform=?",
                _key(player),
            ) as cursor:
                rows = await cursor.fetchall()
        return {
            r[0]: GameProgress(
                r[0],
                r[1],
                r[2],
                r[2] if r[4] and r[2] else None,
                r[3],
                r[3] if r[4] and r[3] else None,
                datetime.fromisoformat(r[5]) if r[5] else None,
            )
            for r in rows
        }

    async def save_title(self, player, title):
        await self.save_titles(player, [title])

    async def save_titles(self, player, titles):
        async with self._database.transaction() as db:
            if not await self._current(db, player):
                return
            await db.executemany(
                "INSERT INTO achievement_titles VALUES (?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(guild_id,user_id,platform,title_id) DO UPDATE SET "
                "name=excluded.name,unlocked=excluded.unlocked,score=excluded.score,"
                "completed=excluded.completed,last_played=excluded.last_played",
                [
                    (
                        *_key(player),
                        title.title_id,
                        title.name,
                        title.unlocked,
                        title.score,
                        int(title.completed),
                        _time(title.last_played),
                    )
                    for title in titles
                ],
            )

    async def insert_event(self, event):
        async with self._database.transaction() as db:
            if not await self._current(db, event.player):
                return False
            cursor = await db.execute(
                "INSERT OR IGNORE INTO achievement_events "
                "(guild_id,user_id,platform,key,kind,title_id,title_name,name,points,"
                "rarity_percentage,rarity,value,occurred_at,image_url,cover_url,description) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    *_key(event.player),
                    event.key,
                    event.kind.value,
                    event.title_id,
                    event.title_name,
                    event.name,
                    event.points,
                    event.rarity_percentage,
                    event.rarity.value,
                    event.value,
                    _time(event.occurred_at),
                    event.image_url,
                    event.cover_url,
                    event.description,
                ),
            )
            return cursor.rowcount > 0

    async def last_image(self, platform: str, title_id: str) -> str | None:
        async with (
            self._database.connection() as db,
            db.execute(
                "SELECT image_url FROM achievement_events WHERE platform=? AND title_id=? "
                "AND image_url IS NOT NULL ORDER BY seq DESC LIMIT 1",
                (platform, title_id),
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return row[0] if row else None

    async def pending(self, platform, guild_id=None):
        sql = (
            "SELECT e.key,e.kind,e.title_id,e.title_name,e.name,e.points,e.rarity_percentage,"
            "e.value,e.occurred_at,l.guild_id,l.user_id,l.platform,l.player_id,l.name,l.linked_at,"
            "e.image_url,e.cover_url,e.description "
            "FROM achievement_events e JOIN achievement_links l ON e.guild_id=l.guild_id "
            "AND e.user_id=l.user_id AND e.platform=l.platform "
            "WHERE e.delivered=0 AND e.platform=?"
        )
        args = [platform]
        if guild_id is not None:
            sql += " AND e.guild_id=?"
            args.append(guild_id)
        async with self._database.connection() as db:  # noqa: SIM117
            async with db.execute(sql + " ORDER BY e.seq", args) as cursor:
                rows = await cursor.fetchall()
        return [
            AchievementEvent(
                AchievementKind(r[1]),
                LinkedPlayer(*r[9:14], datetime.fromisoformat(r[14])),
                r[0],
                datetime.fromisoformat(r[8]),
                *r[2:8],
                image_url=r[15],
                cover_url=r[16],
                description=r[17],
            )
            for r in rows
        ]

    async def mark_delivered(self, event):
        async with self._database.transaction() as db:
            if not await self._current(db, event.player):
                return
            await db.execute(
                "UPDATE achievement_events SET delivered=1 "
                "WHERE guild_id=? AND user_id=? AND platform=? AND key=?",
                (*_key(event.player), event.key),
            )

    async def ranking(self, guild_id, platform):
        async with self._database.connection() as db:  # noqa: SIM117
            async with db.execute(
                "SELECT user_id,name,score FROM achievement_links WHERE guild_id=? "
                "AND platform=? AND score IS NOT NULL ORDER BY score DESC,user_id",
                (guild_id, platform),
            ) as cursor:
                return await cursor.fetchall()

    async def seen_ids(self, platform):
        async with (
            self._database.connection() as db,
            db.execute(
                "SELECT product_id FROM game_pass_seen WHERE platform=?", (platform,)
            ) as cursor,
        ):
            return {row[0] for row in await cursor.fetchall()}

    async def save_seen(self, platform, ids):
        async with self._database.transaction() as db:
            await db.executemany(
                "INSERT OR IGNORE INTO game_pass_seen VALUES (?,?)",
                [(platform, product_id) for product_id in ids],
            )

    async def last_announce(self, platform):
        async with (
            self._database.connection() as db,
            db.execute(
                "SELECT last_announce FROM game_pass_digest WHERE platform=?", (platform,)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        return datetime.fromisoformat(row[0]) if row else None

    async def set_last_announce(self, platform, when):
        async with self._database.transaction() as db:
            await db.execute(
                "INSERT INTO game_pass_digest VALUES (?,?) ON CONFLICT(platform) "
                "DO UPDATE SET last_announce=excluded.last_announce",
                (platform, _time(when)),
            )

    async def queue_game_pass(self, platform, games, guild_ids, now):
        async with self._database.transaction() as db:
            await db.executemany(
                "INSERT OR IGNORE INTO game_pass_seen VALUES (?,?)",
                [(platform, game.product_id) for game in games],
            )
            await db.executemany(
                "INSERT OR IGNORE INTO game_pass_delivery VALUES (?,?,?,?,?)",
                [
                    (
                        platform,
                        game.product_id,
                        guild,
                        json.dumps(
                            {k: v for k, v in asdict(game).items() if k != "queued_at"},
                            ensure_ascii=False,
                        ),
                        _time(now),
                    )
                    for game in games
                    for guild in (guild_ids or [0])
                ],
            )
            await db.execute(
                "DELETE FROM game_pass_delivery WHERE rowid IN (SELECT rowid FROM "
                "game_pass_delivery WHERE platform=? ORDER BY created_at DESC, rowid DESC "
                "LIMIT -1 OFFSET 1000)",
                (platform,),
            )

    async def pending_game_pass(self, platform, guild_ids, cutoff):
        async with self._database.transaction() as db:
            await db.execute(
                "DELETE FROM game_pass_delivery WHERE platform=? AND created_at<=?",
                (platform, _time(cutoff)),
            )
            if guild_ids:
                async with db.execute(
                    "SELECT product_id,name,created_at FROM game_pass_delivery "
                    "WHERE platform=? AND guild_id=0",
                    (platform,),
                ) as cursor:
                    waiting = await cursor.fetchall()
                await db.executemany(
                    "INSERT OR IGNORE INTO game_pass_delivery VALUES (?,?,?,?,?)",
                    [
                        (platform, product_id, guild, name, created)
                        for product_id, name, created in waiting
                        for guild in guild_ids
                    ],
                )
                await db.execute(
                    "DELETE FROM game_pass_delivery WHERE platform=? AND guild_id=0", (platform,)
                )
                await db.execute(
                    "DELETE FROM game_pass_delivery WHERE rowid IN (SELECT rowid FROM "
                    "game_pass_delivery WHERE platform=? ORDER BY created_at DESC, rowid DESC "
                    "LIMIT -1 OFFSET 1000)",
                    (platform,),
                )
            async with db.execute(
                "SELECT guild_id,product_id,name,created_at FROM game_pass_delivery "
                "WHERE platform=? AND guild_id<>0 ORDER BY created_at,rowid",
                (platform,),
            ) as cursor:
                rows = await cursor.fetchall()
        result = {}
        for guild, product_id, name, created_at in rows:
            try:
                data = json.loads(name)
                if not isinstance(data, dict) or data.get("product_id") != product_id:
                    raise ValueError
                if data.get("platforms") is not None:
                    data["platforms"] = tuple(data["platforms"])
                data["queued_at"] = created_at
                game = GamePassGame(**data)
            except ValueError, TypeError:
                game = GamePassGame(product_id, name, queued_at=created_at)
            result.setdefault(guild, []).append(game)
        return result

    async def delivered_game_pass(self, platform, guild_id, games):
        async with self._database.transaction() as db:
            await db.executemany(
                "DELETE FROM game_pass_delivery WHERE platform=? AND guild_id=? AND product_id=?",
                [(platform, guild_id, game.product_id) for game in games],
            )
