from typing import Protocol, runtime_checkable
from uuid import UUID

from anonymia.service.entities.user_preferences import UserPreferences


@runtime_checkable
class UserPreferencesRepository(Protocol):
    async def get(self, user_id: UUID) -> UserPreferences | None: ...
    async def upsert(self, prefs: UserPreferences) -> UserPreferences: ...
