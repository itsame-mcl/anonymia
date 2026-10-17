"""Tests des routes d'authentification.

Utilise httpx.AsyncClient avec l'app FastAPI sans lifespan (pas de BDD).
Le FakeUserRepository remplace PostgresUserRepository via dependency_overrides,
ce qui permet de tester la présentation sans infra.
"""
import uuid
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient

from anonymia.presentation.dependencies import get_app_settings_service, get_auth_service
from anonymia.presentation.main import create_app
from anonymia.service.auth_service import AuthService
from anonymia.service.entities.user import User, UserRole
from anonymia.service.exceptions import PersistenceError
from anonymia.settings import Settings, get_settings

# ≥ 32 octets : PyJWT avertit en dessous (RFC 7518 §3.2, HMAC-SHA256)
_TEST_SECRET = "test-secret-key-32-bytes-minimum-ok"


class FakeUserRepository:
    def __init__(self) -> None:
        self._users: dict[str, User] = {}
        self._hashes: dict[str, str] = {}

    async def create(self, username: str, password_hash: str, role: UserRole) -> User:
        if username in self._users:
            raise PersistenceError(f"Nom d'utilisateur déjà pris : {username}")
        user = User(
            id=uuid.uuid4(),
            username=username,
            role=role,
            created_at=datetime.now(UTC),
        )
        self._users[username] = user
        self._hashes[username] = password_hash
        return user

    async def find_by_username(self, username: str) -> User | None:
        return self._users.get(username)

    async def get_password_hash(self, username: str) -> str | None:
        return self._hashes.get(username)


class _FakeAppSettings:
    def __init__(self, is_open: bool) -> None:
        self._open = is_open

    async def is_registration_open(self) -> bool:
        return self._open


@pytest.fixture
def fake_repo() -> FakeUserRepository:
    return FakeUserRepository()


@pytest.fixture
def test_app(fake_repo: FakeUserRepository):  # type: ignore[no-untyped-def]
    app = create_app(lifespan=False)

    # get_settings et get_auth_service doivent partager la même clé secrète
    # pour que les tokens émis par login soient vérifiables par get_current_user.
    app.dependency_overrides[get_settings] = lambda: Settings(secret_key=_TEST_SECRET)
    app.dependency_overrides[get_app_settings_service] = lambda: _FakeAppSettings(True)
    app.dependency_overrides[get_auth_service] = lambda: AuthService(
        repo=fake_repo,
        secret_key=_TEST_SECRET,
        algorithm="HS256",
        token_expire_minutes=60,
    )
    return app


@pytest.fixture
async def client(test_app) -> AsyncClient:  # type: ignore[no-untyped-def]
    async with AsyncClient(
        transport=ASGITransport(app=test_app), base_url="http://test"
    ) as ac:
        yield ac


# ── POST /auth/register ───────────────────────────────────────────────────────

async def test_register_returns_201_with_user_info(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/register", json={"username": "alice", "password": "motdepasse123"}
    )
    assert response.status_code == 201
    data = response.json()
    assert data["username"] == "alice"
    assert data["role"] == "user"


async def test_register_duplicate_returns_409(client: AsyncClient) -> None:
    await client.post(
        "/auth/register", json={"username": "alice", "password": "motdepasse123"}
    )
    response = await client.post(
        "/auth/register", json={"username": "alice", "password": "autremdp1"}
    )
    assert response.status_code == 409


async def test_register_short_password_returns_422(client: AsyncClient) -> None:
    response = await client.post("/auth/register", json={"username": "alice", "password": "court"})
    assert response.status_code == 422


async def test_register_empty_username_returns_422(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/register", json={"username": "   ", "password": "motdepasse123"}
    )
    assert response.status_code == 422


# ── POST /auth/token ──────────────────────────────────────────────────────────

async def test_login_returns_token(client: AsyncClient) -> None:
    await client.post("/auth/register", json={"username": "alice", "password": "motdepasse123"})
    response = await client.post(
        "/auth/token",
        data={"username": "alice", "password": "motdepasse123"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"


async def test_login_wrong_password_returns_401(client: AsyncClient) -> None:
    await client.post("/auth/register", json={"username": "alice", "password": "motdepasse123"})
    response = await client.post(
        "/auth/token",
        data={"username": "alice", "password": "mauvais"},
    )
    assert response.status_code == 401


async def test_login_unknown_user_returns_401(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/token",
        data={"username": "inconnu", "password": "motdepasse123"},
    )
    assert response.status_code == 401


# ── GET /auth/me ──────────────────────────────────────────────────────────────

async def test_me_returns_current_user(client: AsyncClient) -> None:
    await client.post("/auth/register", json={"username": "alice", "password": "motdepasse123"})
    login = await client.post(
        "/auth/token",
        data={"username": "alice", "password": "motdepasse123"},
    )
    token = login.json()["access_token"]

    response = await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    data = response.json()
    assert data["username"] == "alice"
    assert data["role"] == "user"


async def test_me_without_token_returns_401(client: AsyncClient) -> None:
    response = await client.get("/auth/me")
    assert response.status_code == 401


async def test_me_with_invalid_token_returns_401(client: AsyncClient) -> None:
    response = await client.get("/auth/me", headers={"Authorization": "Bearer jeton.invalide.ici"})
    assert response.status_code == 401


# ── Durcissement (E1, E4, M6) ────────────────────────────────────────────────

async def test_register_closed_by_default(fake_repo: FakeUserRepository) -> None:
    app = create_app(lifespan=False)
    app.dependency_overrides[get_settings] = lambda: Settings(secret_key=_TEST_SECRET)
    app.dependency_overrides[get_app_settings_service] = lambda: _FakeAppSettings(False)
    app.dependency_overrides[get_auth_service] = lambda: AuthService(
        repo=fake_repo, secret_key=_TEST_SECRET, algorithm="HS256", token_expire_minutes=60,
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post(
            "/auth/register", json={"username": "alice", "password": "motdepasse123"}
        )
    assert response.status_code == 403
    assert "alice" not in fake_repo._users


async def test_register_duplicate_message_is_generic(client: AsyncClient) -> None:
    await client.post("/auth/register", json={"username": "alice", "password": "motdepasse123"})
    response = await client.post(
        "/auth/register", json={"username": "alice", "password": "autremdp1"}
    )
    assert response.status_code == 409
    assert "alice" not in response.json()["detail"]


async def test_register_password_over_72_bytes_returns_422(client: AsyncClient) -> None:
    response = await client.post(
        "/auth/register", json={"username": "alice", "password": "x" * 100}
    )
    assert response.status_code == 422


async def test_register_password_over_72_bytes_multibyte_returns_422(client: AsyncClient) -> None:
    # 40 caractères mais 80 octets en UTF-8
    response = await client.post("/auth/register", json={"username": "alice", "password": "é" * 40})
    assert response.status_code == 422


async def test_login_password_over_72_bytes_returns_401_not_500(client: AsyncClient) -> None:
    await client.post("/auth/register", json={"username": "alice", "password": "motdepasse123"})
    response = await client.post(
        "/auth/token", data={"username": "alice", "password": "y" * 100}
    )
    assert response.status_code == 401


# ── GET /auth/registration ────────────────────────────────────────────────────

async def test_registration_status_is_public() -> None:
    for is_open in (True, False):
        app = create_app(lifespan=False)
        app.dependency_overrides[get_app_settings_service] = lambda o=is_open: _FakeAppSettings(o)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            response = await ac.get("/auth/registration")
        assert response.status_code == 200
        assert response.json() == {"open": is_open}
