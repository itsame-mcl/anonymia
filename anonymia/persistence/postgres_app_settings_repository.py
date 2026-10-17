from typing import Any
from uuid import UUID

import psycopg
from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

from anonymia.service.exceptions import PersistenceError


class PostgresAppSettingsRepository:
    def __init__(self, conn: AsyncConnection[Any]) -> None:
        self._conn = conn

    async def get(self, key: str) -> object | None:
        try:
            async with self._conn.cursor() as cur:
                await cur.execute("SELECT value FROM app_settings WHERE key = %s", (key,))
                row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la lecture des réglages") from exc
        return row[0] if row else None

    async def set(self, key: str, value: object, *, updated_by: UUID) -> None:
        try:
            async with self._conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO app_settings (key, value, updated_by)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (key) DO UPDATE
                        SET value      = EXCLUDED.value,
                            updated_by = EXCLUDED.updated_by,
                            updated_at = NOW()
                    """,
                    (key, Jsonb(value), updated_by),
                )
            await self._conn.commit()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la mise à jour des réglages") from exc
