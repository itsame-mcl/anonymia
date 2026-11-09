"""Tests unitaires d'AppSettingsService (politique d'inscription à chaud)."""

import uuid

from anonymia.service.app_settings_service import REGISTRATION_OPEN_KEY, AppSettingsService
from anonymia.service.exceptions import PersistenceError
from anonymia.service.interfaces.app_settings_repository import AppSettingsRepository


class FakeAppSettingsRepository:
    def __init__(self, *, fail: bool = False) -> None:
        self.values: dict[str, object] = {}
        self.updated_by: dict[str, uuid.UUID] = {}
        self._fail = fail

    async def get(self, key: str) -> object | None:
        if self._fail:
            raise PersistenceError("BDD indisponible")
        return self.values.get(key)

    async def set(self, key: str, value: object, *, updated_by: uuid.UUID) -> None:
        if self._fail:
            raise PersistenceError("BDD indisponible")
        self.values[key] = value
        self.updated_by[key] = updated_by


assert isinstance(FakeAppSettingsRepository(), AppSettingsRepository)

_ADMIN = uuid.uuid4()


async def test_default_comes_from_environment_when_no_override() -> None:
    assert (
        await AppSettingsService(
            FakeAppSettingsRepository(), default_registration_open=True
        ).is_registration_open()
        is True
    )
    assert (
        await AppSettingsService(
            FakeAppSettingsRepository(), default_registration_open=False
        ).is_registration_open()
        is False
    )


async def test_database_override_wins_over_environment() -> None:
    repo = FakeAppSettingsRepository()
    svc = AppSettingsService(repo, default_registration_open=False)
    await svc.set_registration_open(True, updated_by=_ADMIN)
    assert await svc.is_registration_open() is True
    assert repo.updated_by[REGISTRATION_OPEN_KEY] == _ADMIN

    await svc.set_registration_open(False, updated_by=_ADMIN)
    assert await svc.is_registration_open() is False


async def test_fails_closed_when_persistence_unavailable() -> None:
    svc = AppSettingsService(FakeAppSettingsRepository(fail=True), default_registration_open=True)
    assert await svc.is_registration_open() is False
