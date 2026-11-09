"""Tests unitaires de AuthService.

Utilise un FakeUserRepository en mémoire — aucune dépendance externe.
Illustre comment tester la logique métier d'authentification de façon isolée.
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from anonymia.service.auth_service import AuthService
from anonymia.service.entities.user import CurrentUser, User, UserRole
from anonymia.service.exceptions import AuthenticationError, PersistenceError
from anonymia.service.interfaces.user_repository import UserRepository

# ── Faux dépôt en mémoire ─────────────────────────────────────────────────────


class FakeUserRepository:
    """Implémentation en mémoire du protocole UserRepository."""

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

    async def find_by_id(self, user_id: uuid.UUID) -> User | None:
        return next((u for u in self._users.values() if u.id == user_id), None)

    async def get_password_hash(self, username: str) -> str | None:
        return self._hashes.get(username)

    async def find_all(self) -> list[User]:
        return list(self._users.values())

    async def update(
        self,
        user_id: uuid.UUID,
        *,
        role: UserRole | None = None,
        is_active: bool | None = None,
    ) -> User | None:
        for uname, u in self._users.items():
            if u.id == user_id:
                from dataclasses import replace

                updated = replace(
                    u,
                    role=role if role is not None else u.role,
                    is_active=is_active if is_active is not None else u.is_active,
                )
                self._users[uname] = updated
                return updated
        return None

    async def delete(self, user_id: uuid.UUID) -> bool:
        for uname, u in list(self._users.items()):
            if u.id == user_id:
                del self._users[uname]
                self._hashes.pop(uname, None)
                return True
        return False


# Vérifie à la construction que FakeUserRepository respecte le protocole.
assert isinstance(FakeUserRepository(), UserRepository)


# ≥ 32 octets : PyJWT avertit en dessous (RFC 7518 §3.2, HMAC-SHA256)
_SECRET = "test-secret-key-for-unit-tests-ok"
_ALGO = "HS256"
_EXPIRE = 60


def _service(repo: FakeUserRepository | None = None) -> AuthService:
    return AuthService(
        repo=repo or FakeUserRepository(),
        secret_key=_SECRET,
        algorithm=_ALGO,
        token_expire_minutes=_EXPIRE,
    )


# ── register ──────────────────────────────────────────────────────────────────


async def test_register_creates_user_with_user_role() -> None:
    svc = _service()
    user = await svc.register("alice", "motdepasse123")
    assert user.username == "alice"
    assert user.role == UserRole.USER


async def test_register_hashes_password() -> None:
    repo = FakeUserRepository()
    svc = _service(repo)
    await svc.register("alice", "motdepasse123")
    stored = await repo.get_password_hash("alice")
    assert stored is not None
    assert stored != "motdepasse123"


async def test_register_duplicate_raises_authentication_error() -> None:
    svc = _service()
    await svc.register("alice", "motdepasse123")
    with pytest.raises(AuthenticationError):
        await svc.register("alice", "autremotdepasse")


# ── login ─────────────────────────────────────────────────────────────────────


async def test_login_returns_token_string() -> None:
    svc = _service()
    await svc.register("alice", "motdepasse123")
    token = await svc.login("alice", "motdepasse123")
    assert isinstance(token, str)
    assert len(token) > 10


async def test_login_wrong_password_raises_authentication_error() -> None:
    svc = _service()
    await svc.register("alice", "motdepasse123")
    with pytest.raises(AuthenticationError):
        await svc.login("alice", "mauvaismdp")


async def test_login_unknown_user_raises_authentication_error() -> None:
    svc = _service()
    with pytest.raises(AuthenticationError):
        await svc.login("inconnu", "motdepasse123")


# ── decode_token ──────────────────────────────────────────────────────────────


async def test_decode_token_returns_current_user() -> None:
    svc = _service()
    user = await svc.register("alice", "motdepasse123")
    token = await svc.login("alice", "motdepasse123")
    current = svc.decode_token(token)
    assert isinstance(current, CurrentUser)
    assert current.user_id == user.id
    assert current.username == "alice"
    assert current.role == UserRole.USER


def test_decode_token_invalid_raises_authentication_error() -> None:
    svc = _service()
    with pytest.raises(AuthenticationError):
        svc.decode_token("ce.nest.pas.un.token")


def test_decode_token_wrong_secret_raises_authentication_error() -> None:
    svc_b = AuthService(
        repo=FakeUserRepository(),
        secret_key="autre-secret-de-32-octets-minimum-x",
        algorithm=_ALGO,
        token_expire_minutes=_EXPIRE,
    )
    # Encode avec _SECRET, decode avec "autre-secret" → doit lever AuthenticationError
    payload = {
        "sub": "alice",
        "role": "user",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }
    token = jwt.encode(payload, _SECRET, algorithm=_ALGO)
    with pytest.raises(AuthenticationError):
        svc_b.decode_token(token)
