"""Tests d'intégration du PostgresAppSettingsRepository.

Prérequis : docker-compose up -d (Postgres sur localhost:5432).
Exécuter avec : pytest -m integration
"""

import os
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import psycopg
import pytest

from anonymia.persistence.postgres_app_settings_repository import PostgresAppSettingsRepository
from anonymia.persistence.postgres_user_repository import PostgresUserRepository
from anonymia.service.entities.user import UserRole

# 127.0.0.1 plutôt que localhost : sur Windows, localhost se résout d'abord en
# ::1 (IPv6) alors que le port Docker n'est publié qu'en IPv4 ; on évite une
# première tentative vouée à l'échec et les cas où elle ne se termine pas.
DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://anonymia:anonymia@127.0.0.1:5432/anonymia"
)


@pytest.fixture
async def conn() -> AsyncGenerator[psycopg.AsyncConnection[Any], None]:
    c = await psycopg.AsyncConnection.connect(DATABASE_URL, connect_timeout=5)
    try:
        yield c
    finally:
        await c.rollback()
        await c.close()


@pytest.fixture
async def admin_id(conn: psycopg.AsyncConnection[Any]) -> uuid.UUID:
    user = await PostgresUserRepository(conn).create(
        f"admin_{uuid.uuid4().hex[:8]}", "hash_mock", UserRole.ADMIN
    )
    return user.id


@pytest.mark.integration
async def test_get_missing_key_returns_none(conn: psycopg.AsyncConnection[Any]) -> None:
    repo = PostgresAppSettingsRepository(conn)
    assert await repo.get(f"absent_{uuid.uuid4().hex}") is None


@pytest.mark.integration
async def test_set_then_get_roundtrip(
    conn: psycopg.AsyncConnection[Any], admin_id: uuid.UUID
) -> None:
    repo = PostgresAppSettingsRepository(conn)
    key = f"test_{uuid.uuid4().hex}"
    await repo.set(key, True, updated_by=admin_id)
    assert await repo.get(key) is True
    await repo.set(key, False, updated_by=admin_id)
    assert await repo.get(key) is False
