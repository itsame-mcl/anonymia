"""Tests d'intégration du PostgresUserRepository.

Prérequis : docker-compose up -d (Postgres sur localhost:5432).
Exécuter avec : pytest -m integration
"""

import os
from collections.abc import AsyncGenerator
from typing import Any

import psycopg
import pytest

from anonymia.persistence.postgres_user_repository import PostgresUserRepository
from anonymia.service.entities.user import User, UserRole
from anonymia.service.exceptions import PersistenceError

# 127.0.0.1 plutôt que localhost : sur Windows, localhost se résout d'abord en
# ::1 (IPv6) alors que le port Docker n'est publié qu'en IPv4 ; on évite une
# première tentative vouée à l'échec et les cas où elle ne se termine pas.
DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://anonymia:anonymia@127.0.0.1:5432/anonymia"
)


@pytest.fixture
async def conn() -> AsyncGenerator[psycopg.AsyncConnection[Any], None]:
    """Connexion dédiée par test ; rollback systématique pour l'isolation."""
    c = await psycopg.AsyncConnection.connect(DATABASE_URL, connect_timeout=5)
    try:
        yield c
    finally:
        await c.rollback()
        await c.close()


@pytest.fixture
def repo(conn: psycopg.AsyncConnection[Any]) -> PostgresUserRepository:
    return PostgresUserRepository(conn)


@pytest.mark.integration
async def test_create_returns_user(repo: PostgresUserRepository) -> None:
    user = await repo.create("alice", "hash_mock", UserRole.USER)

    assert isinstance(user, User)
    assert user.username == "alice"
    assert user.role == UserRole.USER
    assert user.id is not None
    assert user.created_at is not None


@pytest.mark.integration
async def test_find_by_username_existing(repo: PostgresUserRepository) -> None:
    await repo.create("bob", "hash_mock", UserRole.SUPERVISOR)
    user = await repo.find_by_username("bob")

    assert user is not None
    assert user.username == "bob"
    assert user.role == UserRole.SUPERVISOR


@pytest.mark.integration
async def test_find_by_username_missing(repo: PostgresUserRepository) -> None:
    user = await repo.find_by_username("nobody")
    assert user is None


@pytest.mark.integration
async def test_get_password_hash_returns_stored_value(repo: PostgresUserRepository) -> None:
    await repo.create("charlie", "bcrypt_hash_xyz", UserRole.USER)
    h = await repo.get_password_hash("charlie")
    assert h == "bcrypt_hash_xyz"


@pytest.mark.integration
async def test_get_password_hash_missing_user(repo: PostgresUserRepository) -> None:
    h = await repo.get_password_hash("ghost")
    assert h is None


@pytest.mark.integration
async def test_create_duplicate_username_raises(repo: PostgresUserRepository) -> None:
    await repo.create("dave", "hash1", UserRole.USER)
    with pytest.raises(PersistenceError, match="déjà pris"):
        await repo.create("dave", "hash2", UserRole.USER)
