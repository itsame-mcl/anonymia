"""Tests unitaires de AuditService."""
import uuid
from datetime import UTC, datetime

from anonymia.service.audit_service import AuditService
from anonymia.service.entities.audit import AuditEntry


def _entry(
    user_id: uuid.UUID | None = None,
    strategy: str = "masking",
    timestamp: datetime | None = None,
    username: str | None = None,
) -> AuditEntry:
    return AuditEntry(
        id=uuid.uuid4(),
        user_id=user_id or uuid.uuid4(),
        timestamp=timestamp or datetime.now(UTC),
        source_hash="abc123",
        pii_summary={"EMAIL": 1},
        detectors_used=["regex"],
        injection_attempt=False,
        strategy=strategy,
        username=username,
    )


class FakeAuditRepository:
    def __init__(self, entries: list[AuditEntry] | None = None) -> None:
        self._entries = entries or []

    async def create(self, entry: AuditEntry) -> None:
        self._entries.append(entry)

    async def find_all(
        self,
        *,
        username: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        matching = [
            e for e in self._entries
            if (username is None or e.username == username)
        ]
        return matching[offset : offset + limit]


async def test_find_entries_returns_all_when_no_filter() -> None:
    entries = [_entry(), _entry()]
    svc = AuditService(repo=FakeAuditRepository(entries))
    result = await svc.find_entries()
    assert len(result) == 2


async def test_find_entries_filters_by_username() -> None:
    entries = [
        _entry(username="alice"),
        _entry(username="bob"),
        _entry(username="alice"),
    ]
    svc = AuditService(repo=FakeAuditRepository(entries))
    result = await svc.find_entries(username="alice")
    assert len(result) == 2
    assert all(e.username == "alice" for e in result)


async def test_find_entries_empty_repo_returns_empty_list() -> None:
    svc = AuditService(repo=FakeAuditRepository())
    result = await svc.find_entries()
    assert result == []
