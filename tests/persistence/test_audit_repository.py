"""Tests d'intégration du PostgresAuditRepository.

Prérequis : docker-compose up -d (Postgres sur localhost:5432).
Exécuter avec : pytest -m integration
"""

import os
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest

from anonymia.persistence.postgres_audit_repository import PostgresAuditRepository
from anonymia.persistence.postgres_user_repository import PostgresUserRepository
from anonymia.service.entities.audit import AuditEntry
from anonymia.service.entities.user import UserRole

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
async def user_id(conn: psycopg.AsyncConnection[Any]) -> uuid.UUID:
    """Insère un utilisateur et retourne son id pour les FK d'audit."""
    repo = PostgresUserRepository(conn)
    user = await repo.create(f"audit_user_{uuid.uuid4().hex[:8]}", "hash", UserRole.USER)
    return user.id


@pytest.fixture
def repo(conn: psycopg.AsyncConnection[Any]) -> PostgresAuditRepository:
    return PostgresAuditRepository(conn)


def _make_entry(user_id: uuid.UUID, **kwargs: Any) -> AuditEntry:
    defaults: dict[str, Any] = {
        "id": uuid.uuid4(),
        "user_id": user_id,
        "timestamp": datetime.now(UTC),
        "source_hash": "a" * 64,
        "pii_summary": {"EMAIL": 1, "PHONE": 2},
        "detectors_used": ["regex", "llm"],
        "injection_attempt": False,
        "strategy": "masking",
    }
    defaults.update(kwargs)
    return AuditEntry(**defaults)


@pytest.mark.integration
async def test_create_and_find_all_roundtrip(
    repo: PostgresAuditRepository, user_id: uuid.UUID
) -> None:
    entry = _make_entry(user_id)
    await repo.create(entry)

    results = await repo.find_all()

    ids = [r.id for r in results]
    assert entry.id in ids


@pytest.mark.integration
async def test_pii_summary_jsonb_roundtrip(
    repo: PostgresAuditRepository, user_id: uuid.UUID
) -> None:
    entry = _make_entry(user_id, pii_summary={"NIR": 3, "IBAN": 1})
    await repo.create(entry)

    results = await repo.find_all()
    stored = next(r for r in results if r.id == entry.id)

    assert stored.pii_summary == {"NIR": 3, "IBAN": 1}


@pytest.mark.integration
async def test_detectors_used_array_roundtrip(
    repo: PostgresAuditRepository, user_id: uuid.UUID
) -> None:
    entry = _make_entry(user_id, detectors_used=["regex", "spacy"])
    await repo.create(entry)

    results = await repo.find_all()
    stored = next(r for r in results if r.id == entry.id)

    assert stored.detectors_used == ["regex", "spacy"]


@pytest.mark.integration
async def test_find_all_populates_username(
    repo: PostgresAuditRepository, user_id: uuid.UUID, conn: psycopg.AsyncConnection[Any]
) -> None:
    async with conn.cursor() as cur:
        await cur.execute("SELECT username FROM users WHERE id = %s", (user_id,))
        row = await cur.fetchone()
    expected_username = row[0] if row else None

    entry = _make_entry(user_id)
    await repo.create(entry)

    results = await repo.find_all()
    stored = next(r for r in results if r.id == entry.id)

    assert stored.username == expected_username


@pytest.mark.integration
async def test_find_all_filter_by_username(
    repo: PostgresAuditRepository, user_id: uuid.UUID, conn: psycopg.AsyncConnection[Any]
) -> None:
    async with conn.cursor() as cur:
        await cur.execute("SELECT username FROM users WHERE id = %s", (user_id,))
        row = await cur.fetchone()
    username = row[0] if row else None

    entry = _make_entry(user_id)
    await repo.create(entry)

    results = await repo.find_all(username=username)

    assert all(r.username == username for r in results)
    assert any(r.id == entry.id for r in results)
