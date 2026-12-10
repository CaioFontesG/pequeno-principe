import asyncio
import sqlite3
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite


class Database:
    def __init__(self, path: Path):
        self.path = path
        self._lock = asyncio.Lock()
        self._connection: aiosqlite.Connection | None = None

    async def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = await aiosqlite.connect(self.path, isolation_level=None)
        await self._connection.execute("PRAGMA journal_mode=WAL")
        await self._connection.execute("PRAGMA foreign_keys=ON")
        await self._connection.execute("PRAGMA synchronous=NORMAL")
        await self._connection.execute("PRAGMA busy_timeout=5000")

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        """Hold the shared lock; connection() and transaction() are not reentrant."""
        async with self._lock:
            assert self._connection is not None
            await self._connection.execute("BEGIN IMMEDIATE")
            try:
                yield self._connection
                await self._connection.commit()
            except BaseException:
                await self._connection.rollback()
                raise

    @asynccontextmanager
    async def connection(self) -> AsyncIterator[aiosqlite.Connection]:
        """Hold the shared lock; connection() and transaction() are not reentrant."""
        async with self._lock:
            assert self._connection is not None
            yield self._connection

    async def close(self) -> None:
        async with self._lock:
            if self._connection is not None:
                await self._connection.close()
                self._connection = None

    async def migrate(self, directory: Path | None = None) -> None:
        directory = directory or Path(__file__).parent / "migrations"
        paths = sorted(directory.glob("[0-9][0-9][0-9]_*.sql"))
        versions = [path.name.split("_", 1)[0] for path in paths]
        if len(versions) != len(set(versions)):
            raise ValueError("Número de migração duplicado.")
        async with self.transaction() as db:
            await db.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY)"
            )
            for path in paths:
                version = path.name.split("_", 1)[0]
                async with db.execute(
                    "SELECT 1 FROM schema_migrations WHERE version = ?", (version,)
                ) as cursor:
                    if await cursor.fetchone():
                        continue
                statement = ""
                for character in path.read_text(encoding="utf-8"):
                    statement += character
                    if character == ";" and sqlite3.complete_statement(statement):
                        await db.execute(statement)
                        statement = ""
                if statement.strip() and sqlite3.complete_statement(statement + "\n;"):
                    await db.execute(statement)
                elif statement.strip():
                    raise ValueError(f"Migração incompleta: {path.name}")
                await db.execute("INSERT INTO schema_migrations VALUES (?)", (version,))
