"""Tests unitaires de UserService (gestion des comptes), sur un dépôt en mémoire."""

import uuid

import pytest

from anonymia.service.entities.user import UserRole
from anonymia.service.exceptions import (
    InvalidPasswordError,
    SelfModificationError,
    UserAlreadyExistsError,
    UserNotFoundError,
)
from anonymia.service.user_service import UserService
from tests.fakes import FakeUserRepository

_ADMIN_ID = uuid.uuid4()


@pytest.fixture
def repo() -> FakeUserRepository:
    return FakeUserRepository()


@pytest.fixture
def svc(repo: FakeUserRepository) -> UserService:
    return UserService(repo)


# ── create_user ───────────────────────────────────────────────────────────────


async def test_create_user_defaults_to_user_role(svc: UserService) -> None:
    user = await svc.create_user("alice", "motdepasse123")
    assert user.username == "alice"
    assert user.role == UserRole.USER


async def test_create_user_with_chosen_role(svc: UserService) -> None:
    user = await svc.create_user("sup", "motdepasse123", UserRole.SUPERVISOR)
    assert user.role == UserRole.SUPERVISOR


async def test_create_user_stores_a_hash_not_the_password(
    svc: UserService, repo: FakeUserRepository
) -> None:
    await svc.create_user("alice", "motdepasse123")
    stored = await repo.get_password_hash("alice")
    assert stored is not None
    assert stored != "motdepasse123"


async def test_create_user_duplicate_raises(svc: UserService) -> None:
    await svc.create_user("alice", "motdepasse123")
    with pytest.raises(UserAlreadyExistsError):
        await svc.create_user("alice", "autremotdepasse")


@pytest.mark.parametrize("password", ["court", "x" * 100, "é" * 40])
async def test_create_user_rejects_password_out_of_bounds(
    svc: UserService, repo: FakeUserRepository, password: str
) -> None:
    with pytest.raises(InvalidPasswordError):
        await svc.create_user("alice", password)
    assert repo.users == {}


# ── update_user / delete_user ─────────────────────────────────────────────────


async def test_update_user_changes_role_and_keeps_the_rest(svc: UserService) -> None:
    user = await svc.create_user("alice", "motdepasse123")
    updated = await svc.update_user(user.id, acting_admin_id=_ADMIN_ID, role=UserRole.SUPERVISOR)
    assert updated.role == UserRole.SUPERVISOR
    assert updated.is_active is True


async def test_update_unknown_user_raises(svc: UserService) -> None:
    with pytest.raises(UserNotFoundError):
        await svc.update_user(uuid.uuid4(), acting_admin_id=_ADMIN_ID, is_active=False)


async def test_admin_cannot_update_own_account(svc: UserService) -> None:
    with pytest.raises(SelfModificationError):
        await svc.update_user(_ADMIN_ID, acting_admin_id=_ADMIN_ID, role=UserRole.USER)


async def test_delete_user_removes_account(svc: UserService) -> None:
    user = await svc.create_user("alice", "motdepasse123")
    await svc.delete_user(user.id, acting_admin_id=_ADMIN_ID)
    assert await svc.list_users() == []


async def test_delete_unknown_user_raises(svc: UserService) -> None:
    with pytest.raises(UserNotFoundError):
        await svc.delete_user(uuid.uuid4(), acting_admin_id=_ADMIN_ID)


async def test_admin_cannot_delete_own_account(svc: UserService) -> None:
    with pytest.raises(SelfModificationError):
        await svc.delete_user(_ADMIN_ID, acting_admin_id=_ADMIN_ID)
