from datetime import datetime

from anonymia.service.entities.audit import AuditEntry
from anonymia.service.interfaces.audit_repository import AuditRepository


class AuditService:
    """Expose la consultation du journal d'audit pour les superviseurs."""

    def __init__(self, repo: AuditRepository) -> None:
        self._repo = repo

    async def find_entries(
        self,
        *,
        username: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        return await self._repo.find_all(
            username=username,
            date_from=date_from,
            date_to=date_to,
            limit=limit,
            offset=offset,
        )
