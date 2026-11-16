"""Tests unitaires de AuthService (connexion, tokens, revalidation de compte).

Utilise un FakeUserRepository en mémoire — aucune dépendance externe.
Illustre comment tester la logique métier d'authentification de façon isolée.
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from anonymia.service.auth_service import AuthService, decode_token
from anonymia.service.entities.user import CurrentUser, User, UserRole
from anonymia.service.exceptions import AuthenticationError
from anonymia.service.interfaces.user_repository import UserRepository
from anonymia.service.user_service import UserService
from tests.fakes import FakeUserRepository

# Vérifie que FakeUserRepository respecte le protocole.
assert isinstance(FakeUserRepository(), UserRepository)

# ≥ 32 octets : PyJWT avertit en dessous (RFC 7518 §3.2, HMAC-SHA256)
_SECRET = "test-secret-key-for-unit-tests-ok"
_ALGO = "HS256"


@pytest.fixture
def repo() -> FakeUserRepository:
    return FakeUserRepository()


@pytest.fixture
def svc(repo: FakeUserRepository) -> AuthService:
    return AuthService(repo=repo, secret_key=_SECRET, algorithm=_ALGO, token_expire_minutes=60)


@pytest.fixture
async def alice(repo: FakeUserRepository) -> User:
    return await UserService(repo).create_user("alice", "motdepasse123")


# ── login ─────────────────────────────────────────────────────────────────────


async def test_login_returns_token_string(svc: AuthService, alice: User) -> None:
    token = await svc.login("alice", "motdepasse123")
    assert isinstance(token, str)
    assert len(token) > 10


async def test_login_wrong_password_raises_authentication_error(
    svc: AuthService, alice: User
) -> None:
    with pytest.raises(AuthenticationError):
        await svc.login("alice", "mauvaismdp")


async def test_login_unknown_user_raises_authentication_error(svc: AuthService) -> None:
    with pytest.raises(AuthenticationError):
        await svc.login("inconnu", "motdepasse123")


async def test_login_password_over_bcrypt_limit_is_rejected(svc: AuthService, alice: User) -> None:
    with pytest.raises(AuthenticationError):
        await svc.login("alice", "x" * 100)


async def test_login_deactivated_account_is_rejected(
    svc: AuthService, repo: FakeUserRepository, alice: User
) -> None:
    await repo.update(alice.id, is_active=False)
    with pytest.raises(AuthenticationError):
        await svc.login("alice", "motdepasse123")


# ── decode_token ──────────────────────────────────────────────────────────────


async def test_decode_token_returns_current_user(svc: AuthService, alice: User) -> None:
    token = await svc.login("alice", "motdepasse123")
    current = decode_token(token, secret_key=_SECRET, algorithm=_ALGO)
    assert current == CurrentUser(user_id=alice.id, username="alice", role=UserRole.USER)


def test_decode_token_invalid_raises_authentication_error() -> None:
    with pytest.raises(AuthenticationError):
        decode_token("ce.nest.pas.un.token", secret_key=_SECRET, algorithm=_ALGO)


def _token(**claims: object) -> str:
    payload = {"exp": datetime.now(UTC) + timedelta(minutes=5), **claims}
    return jwt.encode(payload, _SECRET, algorithm=_ALGO)


def test_decode_token_wrong_secret_raises_authentication_error() -> None:
    token = _token(sub="alice", uid=str(uuid.uuid4()), role="user")
    with pytest.raises(AuthenticationError):
        decode_token(token, secret_key="autre-secret-de-32-octets-minimum-x", algorithm=_ALGO)


def test_decode_token_expired_raises_authentication_error() -> None:
    token = _token(
        sub="alice",
        uid=str(uuid.uuid4()),
        role="user",
        exp=datetime.now(UTC) - timedelta(minutes=1),
    )
    with pytest.raises(AuthenticationError):
        decode_token(token, secret_key=_SECRET, algorithm=_ALGO)


@pytest.mark.parametrize(
    "claims",
    [
        {"sub": "alice", "role": "user"},  # uid manquant
        {"sub": "alice", "uid": "pas-un-uuid", "role": "user"},
        {"sub": "alice", "uid": str(uuid.uuid4()), "role": "empereur"},
        {"sub": "alice", "uid": 42, "role": "user"},
    ],
)
def test_decode_token_malformed_claims_raise_authentication_error(claims: dict) -> None:
    with pytest.raises(AuthenticationError):
        decode_token(_token(**claims), secret_key=_SECRET, algorithm=_ALGO)


# ── verify_account ────────────────────────────────────────────────────────────


async def test_verify_account_returns_identity_with_current_role(
    svc: AuthService, repo: FakeUserRepository, alice: User
) -> None:
    await repo.update(alice.id, role=UserRole.SUPERVISOR)
    current = await svc.verify_account(alice.id)
    assert current == CurrentUser(user_id=alice.id, username="alice", role=UserRole.SUPERVISOR)


async def test_verify_account_rejects_deactivated_account(
    svc: AuthService, repo: FakeUserRepository, alice: User
) -> None:
    await repo.update(alice.id, is_active=False)
    with pytest.raises(AuthenticationError):
        await svc.verify_account(alice.id)


async def test_verify_account_rejects_unknown_account(svc: AuthService) -> None:
    with pytest.raises(AuthenticationError):
        await svc.verify_account(uuid.uuid4())
