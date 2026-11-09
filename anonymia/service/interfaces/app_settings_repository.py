"""Interface du dépôt des réglages applicatifs modifiables à chaud."""

from typing import Protocol, runtime_checkable
from uuid import UUID


@runtime_checkable
class AppSettingsRepository(Protocol):
    async def get(self, key: str) -> object | None:
        """Retourne la valeur (désérialisée du JSON) du réglage, ou None s'il est absent."""
        ...

    async def set(self, key: str, value: object, *, updated_by: UUID) -> None:
        """Crée ou remplace le réglage, en traçant l'auteur de la modification."""
        ...
