import logging
import uuid
from typing import Any

import psycopg
from psycopg import AsyncConnection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from anonymia.service.entities.user import User, UserRole
from anonymia.service.exceptions import PersistenceError

logger = logging.getLogger(__name__)


def _row_to_user(row: dict[str, Any]) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        role=UserRole(row["role"]),
        created_at=row["created_at"],
    )


class PostgresUserRepository:
    def __init__(self, conn: AsyncConnection[Any]) -> None:
        self._conn = conn

    async def create(self, username: str, password_hash: str, role: UserRole) -> User:
        """Insère un utilisateur et renvoie l'entité avec les valeurs générées par la BDD."""
        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    """
                    INSERT INTO users (id, username, password_hash, role)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id, username, role, created_at
                    """,
                    (uuid.uuid4(), username, password_hash, str(role)),
                )
                row = await cur.fetchone()
        except UniqueViolation as exc:
            raise PersistenceError(f"Nom d'utilisateur déjà pris : {username}") from exc
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la création de l'utilisateur") from exc

        assert row is not None  # RETURNING garantit une ligne si INSERT réussit
        return _row_to_user(row)

    async def find_by_username(self, username: str) -> User | None:
        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    "SELECT id, username, role, created_at FROM users WHERE username = %s",
                    (username,),
                )
                row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la recherche de l'utilisateur") from exc

        return _row_to_user(row) if row else None

    async def get_password_hash(self, username: str) -> str | None:
        try:
            async with self._conn.cursor() as cur:
                await cur.execute(
                    "SELECT password_hash FROM users WHERE username = %s",
                    (username,),
                )
                row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la récupération du hash") from exc

        # psycopg mappe TEXT → str ; le cast est explicite pour la lisibilité
        return str(row[0]) if row else None
