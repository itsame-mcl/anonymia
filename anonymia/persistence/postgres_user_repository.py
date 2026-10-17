import logging
import uuid
from typing import Any
from uuid import UUID

import psycopg
from psycopg import AsyncConnection
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from anonymia.service.entities.user import User, UserRole
from anonymia.service.exceptions import PersistenceError

logger = logging.getLogger(__name__)

_SELECT_COLS = "id, username, role, created_at, is_active"


def _row_to_user(row: dict[str, Any]) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        role=UserRole(row["role"]),
        created_at=row["created_at"],
        is_active=row.get("is_active", True),
    )


class PostgresUserRepository:
    def __init__(self, conn: AsyncConnection[Any]) -> None:
        self._conn = conn

    async def create(self, username: str, password_hash: str, role: UserRole) -> User:
        """Insère un utilisateur et renvoie l'entité avec les valeurs générées par la BDD."""
        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    f"""
                    INSERT INTO users (id, username, password_hash, role)
                    VALUES (%s, %s, %s, %s)
                    RETURNING {_SELECT_COLS}
                    """,
                    (uuid.uuid4(), username, password_hash, str(role)),
                )
                row = await cur.fetchone()
        except UniqueViolation as exc:
            raise PersistenceError(f"Nom d'utilisateur déjà pris : {username}") from exc
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la création de l'utilisateur") from exc

        assert row is not None
        return _row_to_user(row)

    async def find_by_username(self, username: str) -> User | None:
        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    f"SELECT {_SELECT_COLS} FROM users WHERE username = %s",
                    (username,),
                )
                row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la recherche de l'utilisateur") from exc

        return _row_to_user(row) if row else None

    async def get_password_hash(self, username: str) -> str | None:
        """Retourne le hash du mot de passe, ou None si inexistant ou désactivé."""
        try:
            async with self._conn.cursor() as cur:
                await cur.execute(
                    "SELECT password_hash FROM users WHERE username = %s AND is_active = TRUE",
                    (username,),
                )
                row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la récupération du hash") from exc

        return str(row[0]) if row else None

    async def find_all(self) -> list[User]:
        """Retourne tous les utilisateurs, triés par date de création."""
        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    f"SELECT {_SELECT_COLS} FROM users ORDER BY created_at ASC"
                )
                rows = await cur.fetchall()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la liste des utilisateurs") from exc

        return [_row_to_user(r) for r in rows]

    async def update(
        self,
        user_id: UUID,
        *,
        role: UserRole | None = None,
        is_active: bool | None = None,
    ) -> User | None:
        """Met à jour le rôle et/ou l'état d'activation d'un utilisateur."""
        if role is None and is_active is None:
            return await self.find_by_id(user_id)

        parts: list[str] = []
        params: list[Any] = []
        if role is not None:
            parts.append("role = %s")
            params.append(str(role))
        if is_active is not None:
            parts.append("is_active = %s")
            params.append(is_active)
        params.append(user_id)

        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    f"UPDATE users SET {', '.join(parts)} WHERE id = %s RETURNING {_SELECT_COLS}",
                    params,
                )
                row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la mise à jour de l'utilisateur") from exc

        return _row_to_user(row) if row else None

    async def delete(self, user_id: UUID) -> bool:
        """Supprime l'utilisateur et ses données associées (cascade)."""
        try:
            async with self._conn.cursor() as cur:
                await cur.execute("DELETE FROM users WHERE id = %s", (user_id,))
                return cur.rowcount == 1
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la suppression de l'utilisateur") from exc

    async def find_by_id(self, user_id: UUID) -> User | None:
        """Retourne l'utilisateur par identifiant (actif ou non), ou None."""
        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(
                    f"SELECT {_SELECT_COLS} FROM users WHERE id = %s", (user_id,)
                )
                row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la recherche de l'utilisateur") from exc

        return _row_to_user(row) if row else None
