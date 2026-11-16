"""Doublures en mémoire partagées par plusieurs suites de tests."""

import uuid
from dataclasses import replace
from datetime import UTC, datetime

from anonymia.service.entities.user import User, UserRole
from anonymia.service.exceptions import UserAlreadyExistsError


class FakeUserRepository:
    """Implémentation en mémoire du protocole UserRepository."""

    def __init__(self) -> None:
        self.users: dict[str, User] = {}
        self.hashes: dict[str, str] = {}

    async def create(self, username: str, password_hash: str, role: UserRole) -> User:
        if username in self.users:
            raise UserAlreadyExistsError(f"Nom d'utilisateur déjà pris : {username}")
        user = User(id=uuid.uuid4(), username=username, role=role, created_at=datetime.now(UTC))
        self.users[username] = user
        self.hashes[username] = password_hash
        return user

    async def find_by_username(self, username: str) -> User | None:
        return self.users.get(username)

    async def find_by_id(self, user_id: uuid.UUID) -> User | None:
        return next((u for u in self.users.values() if u.id == user_id), None)

    async def get_password_hash(self, username: str) -> str | None:
        user = self.users.get(username)
        return self.hashes[username] if user is not None and user.is_active else None

    async def find_all(self) -> list[User]:
        return list(self.users.values())

    async def update(
        self,
        user_id: uuid.UUID,
        *,
        role: UserRole | None = None,
        is_active: bool | None = None,
    ) -> User | None:
        user = await self.find_by_id(user_id)
        if user is None:
            return None
        updated = replace(
            user,
            role=role if role is not None else user.role,
            is_active=is_active if is_active is not None else user.is_active,
        )
        self.users[user.username] = updated
        return updated

    async def delete(self, user_id: uuid.UUID) -> bool:
        user = await self.find_by_id(user_id)
        if user is None:
            return False
        del self.users[user.username]
        del self.hashes[user.username]
        return True
