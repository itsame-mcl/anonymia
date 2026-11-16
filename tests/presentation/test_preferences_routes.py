"""Tests des routes de préférences (/users/preferences).

Vérifie l'accès (tout utilisateur authentifié) et les opérations GET / PUT.
"""

import uuid
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from anonymia.presentation.dependencies import (
    get_current_user,
    get_preferences_service,
)
from anonymia.presentation.main import create_app
from anonymia.service.entities.user import CurrentUser, UserRole
from anonymia.service.entities.user_preferences import UserPreferences
from anonymia.service.preferences_service import PreferencesService


def _user() -> CurrentUser:
    return CurrentUser(user_id=uuid.uuid4(), username="alice", role=UserRole.USER)


@pytest.fixture
def app_as_user():  # type: ignore[no-untyped-def]
    app = create_app(lifespan=False)
    app.dependency_overrides[get_current_user] = _user
    return app


@pytest.fixture
async def user_client(app_as_user) -> AsyncClient:  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=app_as_user), base_url="http://test") as ac:
        yield ac


# ── Contrôle d'accès ──────────────────────────────────────────────────────────


async def test_get_preferences_requires_auth() -> None:
    app = create_app(lifespan=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/users/preferences")
    assert resp.status_code == 401


# ── GET /users/preferences ────────────────────────────────────────────────────


async def test_get_preferences_returns_defaults_when_not_set(
    app_as_user, user_client: AsyncClient
) -> None:
    fake_repo = AsyncMock()
    fake_repo.get.return_value = None
    app_as_user.dependency_overrides[get_preferences_service] = lambda: PreferencesService(
        fake_repo
    )

    resp = await user_client.get("/users/preferences")

    assert resp.status_code == 200
    data = resp.json()
    assert data["default_strategy"] == "masking"
    assert data["default_detectors"] is None


async def test_get_preferences_returns_saved_values(app_as_user, user_client: AsyncClient) -> None:
    cur = _user()
    app_as_user.dependency_overrides[get_current_user] = lambda: cur

    saved = UserPreferences(
        user_id=cur.user_id,
        default_strategy="pseudonymization",
        default_detectors=["regex", "llm"],
    )
    fake_repo = AsyncMock()
    fake_repo.get.return_value = saved
    app_as_user.dependency_overrides[get_preferences_service] = lambda: PreferencesService(
        fake_repo
    )

    resp = await user_client.get("/users/preferences")

    assert resp.status_code == 200
    data = resp.json()
    assert data["default_strategy"] == "pseudonymization"
    assert data["default_detectors"] == ["regex", "llm"]


# ── PUT /users/preferences ────────────────────────────────────────────────────


async def test_put_preferences_upserts(app_as_user, user_client: AsyncClient) -> None:
    cur = _user()
    app_as_user.dependency_overrides[get_current_user] = lambda: cur

    expected = UserPreferences(
        user_id=cur.user_id,
        default_strategy="llm_direct",
        default_detectors=None,
    )
    fake_repo = AsyncMock()
    fake_repo.upsert.return_value = expected
    app_as_user.dependency_overrides[get_preferences_service] = lambda: PreferencesService(
        fake_repo
    )

    resp = await user_client.put(
        "/users/preferences",
        json={"default_strategy": "llm_direct", "default_detectors": None},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["default_strategy"] == "llm_direct"
    fake_repo.upsert.assert_awaited_once()
    called_prefs: UserPreferences = fake_repo.upsert.call_args[0][0]
    assert called_prefs.user_id == cur.user_id
    assert called_prefs.default_strategy == "llm_direct"


async def test_put_preferences_rejects_invalid_strategy(
    app_as_user, user_client: AsyncClient
) -> None:
    fake_repo = AsyncMock()
    app_as_user.dependency_overrides[get_preferences_service] = lambda: PreferencesService(
        fake_repo
    )

    resp = await user_client.put(
        "/users/preferences",
        json={"default_strategy": "unknown_strategy"},
    )

    assert resp.status_code == 422
    fake_repo.upsert.assert_not_awaited()
