from typing import Protocol, runtime_checkable

from anonymia.service.entities.user import User, UserRole


@runtime_checkable
class UserRepository(Protocol):
    async def create(
        self, username: str, password_hash: str, role: UserRole
    ) -> User: ...

    async def find_by_username(self, username: str) -> User | None: ...

    async def get_password_hash(self, username: str) -> str | None: ...
