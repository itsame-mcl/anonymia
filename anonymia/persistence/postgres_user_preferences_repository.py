from typing import Any
from uuid import UUID

import psycopg
from psycopg import AsyncConnection
from psycopg.rows import dict_row

from anonymia.service.entities.user_preferences import UserPreferences
from anonymia.service.exceptions import PersistenceError


def _row_to_prefs(row: dict[str, Any]) -> UserPreferences:
    return UserPreferences(
        user_id=row["user_id"],
        default_strategy=row["default_strategy"],
        default_detectors=row.get("default_detectors"),
    )


class PostgresUserPreferencesRepository:
    def __init__(self, conn: AsyncConnection[Any]) -> None:
        self._conn = conn

    async def get(self, user_id: UUID) -> UserPreferences | None:
        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    "SELECT user_id, default_strategy, default_detectors "
                    "FROM user_preferences WHERE user_id = %s",
                    (user_id,),
                )
                row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la lecture des préférences") from exc

        return _row_to_prefs(row) if row else None

    async def upsert(self, prefs: UserPreferences) -> UserPreferences:
        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    """
                    INSERT INTO user_preferences (user_id, default_strategy, default_detectors)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (user_id) DO UPDATE
                        SET default_strategy  = EXCLUDED.default_strategy,
                            default_detectors = EXCLUDED.default_detectors,
                            updated_at        = NOW()
                    RETURNING user_id, default_strategy, default_detectors
                    """,
                    (prefs.user_id, prefs.default_strategy, prefs.default_detectors),
                )
                row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la mise à jour des préférences") from exc

        assert row is not None
        return _row_to_prefs(row)
