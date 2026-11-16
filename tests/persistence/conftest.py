"""Connexion Postgres partagée par les tests d'intégration des DAO."""

import os
from collections.abc import AsyncGenerator

import psycopg
import pytest
from psycopg.rows import dict_row

from anonymia.persistence.database import Connection

# 127.0.0.1 et non « localhost » : sous Windows, localhost est résolu en IPv6
# (::1) d'abord, alors que le port publié par Docker n'écoute qu'en IPv4.
DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://anonymia:anonymia@127.0.0.1:5432/anonymia"
)


@pytest.fixture
async def conn() -> AsyncGenerator[Connection, None]:
    """Connexion dédiée par test ; rollback systématique pour l'isolation.

    Même row factory que le pool applicatif (dict_row, cf. create_pool).
    """
    c = await psycopg.AsyncConnection.connect(DATABASE_URL, connect_timeout=5, row_factory=dict_row)
    try:
        yield c
    finally:
        await c.rollback()
        await c.close()
