from typing import Protocol, runtime_checkable
from uuid import UUID

from anonymia.service.entities.user import User, UserRole


@runtime_checkable
class UserRepository(Protocol):
    async def create(self, username: str, password_hash: str, role: UserRole) -> User: ...
    async def find_by_username(self, username: str) -> User | None: ...
    async def get_password_hash(self, username: str) -> str | None: ...
    async def find_all(self) -> list[User]: ...
    async def update(
        self,
        user_id: UUID,
        *,
        role: UserRole | None = None,
        is_active: bool | None = None,
    ) -> User | None: ...
    async def delete(self, user_id: UUID) -> bool: ...
