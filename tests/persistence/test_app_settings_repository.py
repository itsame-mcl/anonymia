"""Tests d'intégration du PostgresAppSettingsRepository.

Prérequis : docker-compose up -d (Postgres sur localhost:5432).
Exécuter avec : pytest -m integration
"""

import uuid

import pytest

from anonymia.persistence.database import Connection
from anonymia.persistence.postgres_app_settings_repository import PostgresAppSettingsRepository
from anonymia.persistence.postgres_user_repository import PostgresUserRepository
from anonymia.service.entities.user import UserRole


@pytest.fixture
async def admin_id(conn: Connection) -> uuid.UUID:
    user = await PostgresUserRepository(conn).create(
        f"admin_{uuid.uuid4().hex[:8]}", "hash_mock", UserRole.ADMIN
    )
    return user.id


@pytest.mark.integration
async def test_get_missing_key_returns_none(conn: Connection) -> None:
    repo = PostgresAppSettingsRepository(conn)
    assert await repo.get(f"absent_{uuid.uuid4().hex}") is None


@pytest.mark.integration
async def test_set_then_get_roundtrip(conn: Connection, admin_id: uuid.UUID) -> None:
    repo = PostgresAppSettingsRepository(conn)
    key = f"test_{uuid.uuid4().hex}"
    await repo.set(key, True, updated_by=admin_id)
    assert await repo.get(key) is True
    await repo.set(key, False, updated_by=admin_id)
    assert await repo.get(key) is False
