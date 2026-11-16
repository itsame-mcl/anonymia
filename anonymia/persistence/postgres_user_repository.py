import uuid
from typing import Any
from uuid import UUID

import psycopg
from psycopg.errors import UniqueViolation

from anonymia.persistence.database import Connection
from anonymia.service.entities.user import User, UserRole
from anonymia.service.exceptions import PersistenceError, UserAlreadyExistsError

# Le hash du mot de passe n'en fait pas partie : il ne sort de la BDD que par
# get_password_hash, jamais dans une entité User.
_COLUMNS = "id, username, role, created_at, is_active"


def _row_to_user(row: dict[str, Any]) -> User:
    return User(
        id=row["id"],
        username=row["username"],
        role=UserRole(row["role"]),
        created_at=row["created_at"],
        is_active=row["is_active"],
    )


class PostgresUserRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    async def create(self, username: str, password_hash: str, role: UserRole) -> User:
        """Insère un utilisateur et renvoie l'entité avec les valeurs générées par la BDD."""
        try:
            cur = await self._conn.execute(
                f"""
                INSERT INTO users (id, username, password_hash, role)
                VALUES (%s, %s, %s, %s)
                RETURNING {_COLUMNS}
                """,
                (uuid.uuid4(), username, password_hash, str(role)),
            )
            row = await cur.fetchone()
        except UniqueViolation as exc:
            raise UserAlreadyExistsError(f"Nom d'utilisateur déjà pris : {username}") from exc
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la création de l'utilisateur") from exc

        assert row is not None
        return _row_to_user(row)

    async def find_by_username(self, username: str) -> User | None:
        try:
            cur = await self._conn.execute(
                f"SELECT {_COLUMNS} FROM users WHERE username = %s", (username,)
            )
            row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la recherche de l'utilisateur") from exc

        return _row_to_user(row) if row else None

    async def find_by_id(self, user_id: UUID) -> User | None:
        """Retourne l'utilisateur par identifiant (actif ou non), ou None."""
        try:
            cur = await self._conn.execute(
                f"SELECT {_COLUMNS} FROM users WHERE id = %s", (user_id,)
            )
            row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la recherche de l'utilisateur") from exc

        return _row_to_user(row) if row else None

    async def get_password_hash(self, username: str) -> str | None:
        """Retourne le hash du mot de passe, ou None si inexistant ou désactivé."""
        try:
            cur = await self._conn.execute(
                "SELECT password_hash FROM users WHERE username = %s AND is_active = TRUE",
                (username,),
            )
            row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la récupération du hash") from exc

        return row["password_hash"] if row else None

    async def find_all(self) -> list[User]:
        """Retourne tous les utilisateurs, triés par date de création."""
        try:
            cur = await self._conn.execute(f"SELECT {_COLUMNS} FROM users ORDER BY created_at ASC")
            rows = await cur.fetchall()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la liste des utilisateurs") from exc

        return [_row_to_user(row) for row in rows]

    async def update(
        self,
        user_id: UUID,
        *,
        role: UserRole | None = None,
        is_active: bool | None = None,
    ) -> User | None:
        """Met à jour le rôle et/ou l'état d'activation ; None si le compte n'existe pas.

        COALESCE garde la valeur en place pour tout paramètre laissé à None :
        la requête reste statique, quels que soient les champs modifiés.
        """
        try:
            cur = await self._conn.execute(
                f"""
                UPDATE users
                SET role      = COALESCE(%s, role),
                    is_active = COALESCE(%s, is_active)
                WHERE id = %s
                RETURNING {_COLUMNS}
                """,
                (str(role) if role is not None else None, is_active, user_id),
            )
            row = await cur.fetchone()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la mise à jour de l'utilisateur") from exc

        return _row_to_user(row) if row else None

    async def delete(self, user_id: UUID) -> bool:
        """Supprime l'utilisateur et ses données associées (cascade) ; False si absent."""
        try:
            cur = await self._conn.execute("DELETE FROM users WHERE id = %s", (user_id,))
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la suppression de l'utilisateur") from exc

        return cur.rowcount == 1
