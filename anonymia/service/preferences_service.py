from uuid import UUID

from anonymia.service.entities.user_preferences import UserPreferences
from anonymia.service.interfaces.user_preferences_repository import UserPreferencesRepository


class PreferencesService:
    """Préférences d'un utilisateur (stratégie et détecteurs par défaut)."""

    def __init__(self, repo: UserPreferencesRepository) -> None:
        self._repo = repo

    async def get(self, user_id: UUID) -> UserPreferences:
        """Préférences enregistrées, ou les valeurs par défaut si aucune ne l'est."""
        return await self._repo.get(user_id) or UserPreferences(user_id=user_id)

    async def save(self, preferences: UserPreferences) -> UserPreferences:
        return await self._repo.upsert(preferences)
