import uuid
from unittest.mock import AsyncMock

from anonymia.service.entities.user_preferences import UserPreferences
from anonymia.service.preferences_service import PreferencesService


async def test_get_returns_defaults_when_nothing_is_saved() -> None:
    repo = AsyncMock()
    repo.get.return_value = None
    user_id = uuid.uuid4()

    prefs = await PreferencesService(repo).get(user_id)

    assert prefs == UserPreferences(
        user_id=user_id, default_strategy="masking", default_detectors=None
    )


async def test_get_returns_saved_preferences() -> None:
    saved = UserPreferences(
        user_id=uuid.uuid4(), default_strategy="pseudonymization", default_detectors=["regex"]
    )
    repo = AsyncMock()
    repo.get.return_value = saved

    assert await PreferencesService(repo).get(saved.user_id) == saved


async def test_save_persists_through_the_repository() -> None:
    prefs = UserPreferences(user_id=uuid.uuid4(), default_strategy="llm_direct")
    repo = AsyncMock()
    repo.upsert.return_value = prefs

    assert await PreferencesService(repo).save(prefs) == prefs
    repo.upsert.assert_awaited_once_with(prefs)
