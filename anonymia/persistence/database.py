"""Utilitaires de connexion et d'initialisation du schéma Postgres."""
import logging
import uuid
from pathlib import Path
from typing import Any

import bcrypt
from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

logger = logging.getLogger(__name__)

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def create_pool(dsn: str, *, min_size: int = 1, max_size: int = 10) -> AsyncConnectionPool:
    """Crée un pool de connexions asynchrone (à ouvrir via pool.open())."""
    return AsyncConnectionPool(conninfo=dsn, min_size=min_size, max_size=max_size, open=False)


async def bootstrap_schema(conn: AsyncConnection[Any]) -> None:
    """Applique toutes les migrations SQL dans l'ordre (idempotentes)."""
    migrations = sorted(_MIGRATIONS_DIR.glob("*.sql"))
    for migration in migrations:
        await conn.execute(migration.read_text(encoding="utf-8"))
    await conn.commit()
    logger.info("Schéma Postgres initialisé (%d migrations).", len(migrations))


async def bootstrap_admin(
    conn: AsyncConnection[Any], username: str, password: str
) -> None:
    """Crée un utilisateur admin si le nom d'utilisateur n'existe pas encore.

    Idempotent : ON CONFLICT DO NOTHING garantit la sécurité en cas de redémarrage.
    """
    password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    await conn.execute(
        """
        INSERT INTO users (id, username, password_hash, role)
        VALUES (%s, %s, %s, 'admin')
        ON CONFLICT (username) DO NOTHING
        """,
        (uuid.uuid4(), username, password_hash),
    )
    await conn.commit()
    logger.info("Utilisateur admin '%s' bootstrappé (ou déjà existant).", username)
