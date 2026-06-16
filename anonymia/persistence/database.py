"""Utilitaires de connexion et d'initialisation du schéma Postgres."""
import logging
from pathlib import Path
from typing import Any

from psycopg import AsyncConnection
from psycopg_pool import AsyncConnectionPool

logger = logging.getLogger(__name__)

_MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def create_pool(dsn: str, *, min_size: int = 1, max_size: int = 10) -> AsyncConnectionPool:
    """Crée un pool de connexions asynchrone (à ouvrir via pool.open())."""
    return AsyncConnectionPool(conninfo=dsn, min_size=min_size, max_size=max_size, open=False)


async def bootstrap_schema(conn: AsyncConnection[Any]) -> None:
    """Applique 001_initial.sql (idempotent — CREATE TABLE IF NOT EXISTS)."""
    script = (_MIGRATIONS_DIR / "001_initial.sql").read_text(encoding="utf-8")
    await conn.execute(script)
    await conn.commit()
    logger.info("Schéma Postgres initialisé.")
