"""Utilitaires de connexion et d'initialisation du schéma Postgres."""

import logging
import uuid
from pathlib import Path
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from anonymia.service.exceptions import PersistenceError

logger = logging.getLogger(__name__)

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"

# Type des connexions manipulées par les DAO : chaque ligne lue est un dict
# {colonne: valeur} (row factory `dict_row`, configurée une fois sur le pool).
type Connection = AsyncConnection[dict[str, Any]]


def create_pool(dsn: str, *, min_size: int = 1, max_size: int = 10) -> AsyncConnectionPool:
    """Crée un pool de connexions asynchrone (à ouvrir via pool.open())."""
    return AsyncConnectionPool(
        conninfo=dsn,
        min_size=min_size,
        max_size=max_size,
        kwargs={"row_factory": dict_row},
        open=False,
    )


async def open_pool(dsn: str, *, timeout: float = 10.0) -> AsyncConnectionPool:
    """Crée et ouvre le pool ; lève PersistenceError si la base ne répond pas.

    La DSN n'apparaît ni dans le message ni dans les logs : elle contient le
    mot de passe de la base.
    """
    pool = create_pool(dsn)
    try:
        await pool.open(wait=True, timeout=timeout)
    except PoolTimeout as exc:
        await pool.close()
        raise PersistenceError("Base de données inaccessible au démarrage") from exc
    return pool


async def bootstrap_schema(conn: AsyncConnection[Any]) -> None:
    """Applique toutes les migrations SQL dans l'ordre (idempotentes)."""
    migrations = sorted(_MIGRATIONS_DIR.glob("*.sql"))
    for migration in migrations:
        await conn.execute(migration.read_text(encoding="utf-8"))
    await conn.commit()
    logger.info("Schéma Postgres initialisé (%d migrations).", len(migrations))


async def _bootstrap_from_cli() -> None:
    """Applique les migrations sur la BDD pointée par DATABASE_URL / .env.

    Point d'entrée pour la CI et le développement local :
        uv run python -m anonymia.persistence.database
    (l'API le fait déjà au démarrage quand BOOTSTRAP_DB=true — ce module
    sert quand on veut le schéma sans lancer l'API, ex. tests d'intégration.)
    """
    from anonymia.settings import get_settings

    conn = await AsyncConnection.connect(get_settings().database_url)
    try:
        await bootstrap_schema(conn)
    finally:
        await conn.close()


async def bootstrap_admin(conn: AsyncConnection[Any], username: str, password_hash: str) -> None:
    """Crée un utilisateur admin si le nom d'utilisateur n'existe pas encore.

    Idempotent : ON CONFLICT DO NOTHING garantit la sécurité en cas de redémarrage.
    """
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


if __name__ == "__main__":
    import asyncio
    import selectors
    import sys

    logging.basicConfig(level=logging.INFO)
    if sys.platform == "win32":
        # psycopg async requiert SelectorEventLoop (cf. run_dev.py)
        asyncio.run(
            _bootstrap_from_cli(),
            loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()),
        )
    else:
        asyncio.run(_bootstrap_from_cli())
