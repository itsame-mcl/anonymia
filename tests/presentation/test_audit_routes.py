"""Tests des routes d'audit (/audit).

Vérifie le contrôle d'accès (superviseur only) et la délégation au service.
"""
import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from anonymia.presentation.dependencies import (
    get_audit_service,
    get_current_user,
    get_verified_user,
    require_supervisor,
)
from anonymia.presentation.main import create_app
from anonymia.service.entities.audit import AuditEntry
from anonymia.service.entities.user import CurrentUser, UserRole


def _entry(username: str = "alice") -> AuditEntry:
    return AuditEntry(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        timestamp=datetime.now(UTC),
        source_hash="abc123",
        pii_summary={"EMAIL": 1},
        detectors_used=["regex"],
        injection_attempt=False,
        strategy="masking",
        username=username,
    )


def _supervisor() -> CurrentUser:
    return CurrentUser(
        user_id=uuid.uuid4(), username="sup", role=UserRole.SUPERVISOR
    )


def _regular_user() -> CurrentUser:
    return CurrentUser(
        user_id=uuid.uuid4(), username="alice", role=UserRole.USER
    )


@pytest.fixture
def app_as_supervisor():  # type: ignore[no-untyped-def]
    app = create_app(lifespan=False)
    app.dependency_overrides[get_current_user] = _supervisor
    app.dependency_overrides[get_verified_user] = _supervisor
    app.dependency_overrides[require_supervisor] = _supervisor
    return app


@pytest.fixture
def app_as_user():  # type: ignore[no-untyped-def]
    app = create_app(lifespan=False)
    app.dependency_overrides[get_current_user] = _regular_user
    app.dependency_overrides[get_verified_user] = _regular_user
    return app


@pytest.fixture
async def supervisor_client(app_as_supervisor) -> AsyncClient:  # type: ignore[no-untyped-def]
    async with AsyncClient(
        transport=ASGITransport(app=app_as_supervisor), base_url="http://test"
    ) as ac:
        yield ac


@pytest.fixture
async def user_client(app_as_user) -> AsyncClient:  # type: ignore[no-untyped-def]
    async with AsyncClient(
        transport=ASGITransport(app=app_as_user), base_url="http://test"
    ) as ac:
        yield ac


# ── Contrôle d'accès ──────────────────────────────────────────────────────────

async def test_audit_requires_auth() -> None:
    app = create_app(lifespan=False)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as ac:
        response = await ac.get("/audit")
    assert response.status_code == 401


async def test_audit_forbidden_for_regular_user(user_client: AsyncClient) -> None:
    response = await user_client.get("/audit")
    assert response.status_code == 403


# ── Fonctionnement nominal ─────────────────────────────────────────────────────

async def test_audit_returns_entries_for_supervisor(
    app_as_supervisor, supervisor_client: AsyncClient
) -> None:
    entries = [_entry("alice"), _entry("bob")]
    fake_svc = AsyncMock()
    fake_svc.find_entries.return_value = entries
    app_as_supervisor.dependency_overrides[get_audit_service] = lambda: fake_svc

    response = await supervisor_client.get("/audit")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    assert data[0]["username"] == "alice"
    assert data[1]["username"] == "bob"


async def test_audit_passes_username_filter(
    app_as_supervisor, supervisor_client: AsyncClient
) -> None:
    fake_svc = AsyncMock()
    fake_svc.find_entries.return_value = [_entry("alice")]
    app_as_supervisor.dependency_overrides[get_audit_service] = lambda: fake_svc

    response = await supervisor_client.get("/audit?username=alice")

    assert response.status_code == 200
    fake_svc.find_entries.assert_awaited_once_with(
        username="alice", date_from=None, date_to=None, limit=100, offset=0
    )


async def test_audit_empty_list_returns_200(
    app_as_supervisor, supervisor_client: AsyncClient
) -> None:
    fake_svc = AsyncMock()
    fake_svc.find_entries.return_value = []
    app_as_supervisor.dependency_overrides[get_audit_service] = lambda: fake_svc

    response = await supervisor_client.get("/audit")

    assert response.status_code == 200
    assert response.json() == []


# ── Pagination (M3) ──────────────────────────────────────────────────────────

async def test_audit_page_size_above_max_returns_422(
    app_as_supervisor, supervisor_client: AsyncClient
) -> None:
    app_as_supervisor.dependency_overrides[get_audit_service] = lambda: AsyncMock()
    response = await supervisor_client.get("/audit?limit=501")
    assert response.status_code == 422


async def test_audit_passes_pagination_params(
    app_as_supervisor, supervisor_client: AsyncClient
) -> None:
    fake_svc = AsyncMock()
    fake_svc.find_entries.return_value = []
    app_as_supervisor.dependency_overrides[get_audit_service] = lambda: fake_svc

    response = await supervisor_client.get("/audit?limit=20&offset=40")

    assert response.status_code == 200
    fake_svc.find_entries.assert_awaited_once_with(
        username=None, date_from=None, date_to=None, limit=20, offset=40
    )
