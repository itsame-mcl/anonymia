"""Interface du dépôt d'audit."""
from datetime import datetime
from typing import Protocol, runtime_checkable

from anonymia.service.entities.audit import AuditEntry


@runtime_checkable
class AuditRepository(Protocol):
    async def create(self, entry: AuditEntry) -> None:
        """Persiste une nouvelle entrée d'audit."""
        ...

    async def find_all(
        self,
        *,
        username: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
    ) -> list[AuditEntry]:
        """Retourne les entrées d'audit, filtrées par username et/ou période.

        Résultats triés par timestamp décroissant (plus récent en premier).
        `username` filtre sur le nom de l'utilisateur ayant déclenché le traitement.
        """
        ...
