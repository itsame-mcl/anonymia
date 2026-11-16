"""Tests des routes d'administration (/admin/users).

Vérifie le contrôle d'accès (admin only) et les opérations CRUD.
"""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from anonymia.presentation.dependencies import (
    get_app_settings_service,
    get_current_user,
    get_user_service,
    get_verified_user,
    require_admin,
)
from anonymia.presentation.main import create_app
from anonymia.service.entities.user import CurrentUser, User, UserRole
from anonymia.service.exceptions import UserAlreadyExistsError
from anonymia.service.user_service import UserService


def _make_user(
    username: str = "alice",
    role: UserRole = UserRole.USER,
    is_active: bool = True,
) -> User:
    return User(
        id=uuid.uuid4(),
        username=username,
        role=role,
        created_at=datetime.now(UTC),
        is_active=is_active,
    )


def _admin() -> CurrentUser:
    return CurrentUser(user_id=uuid.uuid4(), username="admin", role=UserRole.ADMIN)


def _supervisor() -> CurrentUser:
    return CurrentUser(user_id=uuid.uuid4(), username="sup", role=UserRole.SUPERVISOR)


def _user() -> CurrentUser:
    return CurrentUser(user_id=uuid.uuid4(), username="alice", role=UserRole.USER)


@pytest.fixture
def app_as_admin():  # type: ignore[no-untyped-def]
    app = create_app(lifespan=False)
    app.dependency_overrides[get_current_user] = _admin
    app.dependency_overrides[get_verified_user] = _admin
    app.dependency_overrides[require_admin] = _admin
    return app


@pytest.fixture
def app_as_supervisor():  # type: ignore[no-untyped-def]
    app = create_app(lifespan=False)
    app.dependency_overrides[get_current_user] = _supervisor
    app.dependency_overrides[get_verified_user] = _supervisor
    return app


@pytest.fixture
def app_as_user():  # type: ignore[no-untyped-def]
    app = create_app(lifespan=False)
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_verified_user] = _user
    return app


@pytest.fixture
async def admin_client(app_as_admin) -> AsyncClient:  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=app_as_admin), base_url="http://test") as ac:
        yield ac


# ── Contrôle d'accès ──────────────────────────────────────────────────────────


async def test_list_users_requires_auth() -> None:
    app = create_app(lifespan=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get("/admin/users")
    assert resp.status_code == 401


async def test_list_users_forbidden_for_supervisor(app_as_supervisor) -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app_as_supervisor), base_url="http://test"
    ) as ac:
        resp = await ac.get("/admin/users")
    assert resp.status_code == 403


async def test_list_users_forbidden_for_user(app_as_user) -> None:
    async with AsyncClient(transport=ASGITransport(app=app_as_user), base_url="http://test") as ac:
        resp = await ac.get("/admin/users")
    assert resp.status_code == 403


# ── GET /admin/users ──────────────────────────────────────────────────────────


async def test_list_users_returns_all(app_as_admin, admin_client: AsyncClient) -> None:
    users = [_make_user("alice"), _make_user("bob", role=UserRole.SUPERVISOR)]
    fake_repo = AsyncMock()
    fake_repo.find_all.return_value = users
    app_as_admin.dependency_overrides[get_user_service] = lambda: UserService(fake_repo)

    resp = await admin_client.get("/admin/users")

    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    assert data[0]["username"] == "alice"
    assert data[0]["is_active"] is True
    assert data[1]["role"] == "supervisor"


# ── POST /admin/users ─────────────────────────────────────────────────────────


async def test_create_user_returns_201(app_as_admin, admin_client: AsyncClient) -> None:
    created = _make_user("charlie", role=UserRole.SUPERVISOR)
    fake_users = AsyncMock()
    fake_users.create_user.return_value = created
    app_as_admin.dependency_overrides[get_user_service] = lambda: fake_users

    resp = await admin_client.post(
        "/admin/users",
        json={"username": "charlie", "password": "Secr3tPwd!", "role": "supervisor"},
    )

    assert resp.status_code == 201
    assert resp.json()["username"] == "charlie"
    assert resp.json()["role"] == "supervisor"


async def test_create_user_409_on_duplicate(app_as_admin, admin_client: AsyncClient) -> None:
    fake_users = AsyncMock()
    fake_users.create_user.side_effect = UserAlreadyExistsError("Nom d'utilisateur déjà pris")
    app_as_admin.dependency_overrides[get_user_service] = lambda: fake_users

    resp = await admin_client.post(
        "/admin/users",
        json={"username": "alice", "password": "Secr3tPwd!"},
    )

    assert resp.status_code == 409


# ── PATCH /admin/users/{id} ───────────────────────────────────────────────────


async def test_update_user_role(app_as_admin, admin_client: AsyncClient) -> None:
    target_id = uuid.uuid4()
    updated = _make_user("alice", role=UserRole.SUPERVISOR)
    fake_repo = AsyncMock()
    fake_repo.update.return_value = updated
    app_as_admin.dependency_overrides[get_user_service] = lambda: UserService(fake_repo)

    resp = await admin_client.patch(f"/admin/users/{target_id}", json={"role": "supervisor"})

    assert resp.status_code == 200
    assert resp.json()["role"] == "supervisor"


async def test_update_user_404(app_as_admin, admin_client: AsyncClient) -> None:
    missing_id = uuid.uuid4()
    fake_repo = AsyncMock()
    fake_repo.update.return_value = None
    app_as_admin.dependency_overrides[get_user_service] = lambda: UserService(fake_repo)

    resp = await admin_client.patch(f"/admin/users/{missing_id}", json={"is_active": False})

    assert resp.status_code == 404


async def test_update_self_returns_422(app_as_admin, admin_client: AsyncClient) -> None:
    admin_cur = _admin()
    fake_repo = AsyncMock()
    app_as_admin.dependency_overrides[get_current_user] = lambda: admin_cur
    app_as_admin.dependency_overrides[require_admin] = lambda: admin_cur
    app_as_admin.dependency_overrides[get_user_service] = lambda: UserService(fake_repo)

    resp = await admin_client.patch(f"/admin/users/{admin_cur.user_id}", json={"role": "user"})

    assert resp.status_code == 422


# ── DELETE /admin/users/{id} ──────────────────────────────────────────────────


async def test_delete_user_204(app_as_admin, admin_client: AsyncClient) -> None:
    target_id = uuid.uuid4()
    fake_repo = AsyncMock()
    fake_repo.delete.return_value = True
    app_as_admin.dependency_overrides[get_user_service] = lambda: UserService(fake_repo)

    resp = await admin_client.delete(f"/admin/users/{target_id}")

    assert resp.status_code == 204


async def test_delete_user_404(app_as_admin, admin_client: AsyncClient) -> None:
    missing_id = uuid.uuid4()
    fake_repo = AsyncMock()
    fake_repo.delete.return_value = False
    app_as_admin.dependency_overrides[get_user_service] = lambda: UserService(fake_repo)

    resp = await admin_client.delete(f"/admin/users/{missing_id}")

    assert resp.status_code == 404


async def test_delete_self_returns_422(app_as_admin, admin_client: AsyncClient) -> None:
    admin_cur = _admin()
    fake_repo = AsyncMock()
    app_as_admin.dependency_overrides[get_current_user] = lambda: admin_cur
    app_as_admin.dependency_overrides[require_admin] = lambda: admin_cur
    app_as_admin.dependency_overrides[get_user_service] = lambda: UserService(fake_repo)

    resp = await admin_client.delete(f"/admin/users/{admin_cur.user_id}")

    assert resp.status_code == 422


# ── Politique d'inscription (GET / PUT /admin/settings) ──────────────────────


class _FakeAppSettings:
    def __init__(self, is_open: bool = False) -> None:
        self.is_open = is_open
        self.updated_by: uuid.UUID | None = None

    async def is_registration_open(self) -> bool:
        return self.is_open

    async def set_registration_open(self, is_open: bool, *, updated_by: uuid.UUID) -> bool:
        self.is_open = is_open
        self.updated_by = updated_by
        return is_open


async def test_get_settings_requires_admin(app_as_supervisor) -> None:
    app_as_supervisor.dependency_overrides[get_app_settings_service] = _FakeAppSettings
    async with AsyncClient(
        transport=ASGITransport(app=app_as_supervisor), base_url="http://test"
    ) as ac:
        assert (await ac.get("/admin/settings")).status_code == 403
        resp = await ac.put("/admin/settings", json={"registration_open": True})
    assert resp.status_code == 403


async def test_get_settings_returns_registration_policy(
    app_as_admin, admin_client: AsyncClient
) -> None:
    app_as_admin.dependency_overrides[get_app_settings_service] = lambda: _FakeAppSettings(True)
    resp = await admin_client.get("/admin/settings")
    assert resp.status_code == 200
    assert resp.json() == {"registration_open": True}


async def test_update_settings_toggles_registration_and_traces_admin(
    app_as_admin, admin_client: AsyncClient
) -> None:
    fake = _FakeAppSettings(False)
    app_as_admin.dependency_overrides[get_app_settings_service] = lambda: fake

    resp = await admin_client.put("/admin/settings", json={"registration_open": True})

    assert resp.status_code == 200
    assert resp.json() == {"registration_open": True}
    assert fake.is_open is True
    assert fake.updated_by is not None


async def test_update_settings_rejects_invalid_body(
    app_as_admin, admin_client: AsyncClient
) -> None:
    app_as_admin.dependency_overrides[get_app_settings_service] = _FakeAppSettings
    resp = await admin_client.put("/admin/settings", json={"registration_open": "oui"})
    assert resp.status_code == 422
