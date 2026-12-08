"""Tests unitaires de AnonymizationService.

Illustre la composition service/service : AnonymizationService délègue la
détection à DetectionService et l'anonymisation à AnonymizationStrategy,
tous deux mockés ici. L'AuditRepository est fakéé pour vérifier que le
service journalise effectivement chaque traitement.
"""

import uuid
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

from anonymia.service.anonymization_service import AnonymizationService
from anonymia.service.entities.audit import AuditEntry
from anonymia.service.entities.detection_result import DetectionResult
from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.entities.pii import PIISpan, PIIType
from anonymia.service.exceptions import PersistenceError


def _span(pii_type: PIIType, start: int, end: int, text: str) -> PIISpan:
    return PIISpan(
        type=pii_type,
        start=start,
        end=end,
        text=text,
        confidence=1.0,
        detector_name="mock",
    )


class FakeAuditRepository:
    """Faux dépôt d'audit en mémoire pour les tests unitaires."""

    def __init__(self) -> None:
        self.created: list[AuditEntry] = []

    async def create(self, entry: AuditEntry) -> None:
        self.created.append(entry)

    async def find_all(
        self,
        *,
        username: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        return list(self.created)[offset : offset + limit]


_USER_ID = uuid.uuid4()


def _make_service(
    spans: list[PIISpan],
    doc: AnonymizedDocument,
    audit_repo: FakeAuditRepository | None = None,
) -> tuple[AnonymizationService, FakeAuditRepository]:
    detection = AsyncMock()
    detection.detect_all.return_value = DetectionResult(spans=tuple(spans))
    detection.detector_names = MagicMock(return_value=["mock"])

    strategy = AsyncMock()
    strategy.apply.return_value = doc
    strategy.name.return_value = doc.strategy

    repo = audit_repo or FakeAuditRepository()
    svc = AnonymizationService(detection_service=detection, audit_repository=repo)
    return svc, repo


async def test_anonymize_calls_detect_then_strategy() -> None:
    span = _span(PIIType.EMAIL, 0, 10, "a@test.com")
    doc = AnonymizedDocument(
        source_id="abc123",
        content="[EMAIL_1]",
        strategy="masking",
        pii_count={PIIType.EMAIL: 1},
    )
    svc, _ = _make_service([span], doc)

    strategy = AsyncMock()
    strategy.apply.return_value = doc

    result = await svc.anonymize("a@test.com", strategy=strategy, user_id=_USER_ID)

    assert result == doc
    svc._detection_service.detect_all.assert_awaited_once_with("a@test.com", enabled_detectors=None)
    strategy.apply.assert_awaited_once_with("a@test.com", [span], injection_suspected=False)


async def test_anonymize_logs_audit_entry() -> None:
    doc = AnonymizedDocument(
        source_id="abc123",
        content="[EMAIL_1]",
        strategy="masking",
        pii_count={PIIType.EMAIL: 1},
    )
    svc, repo = _make_service([_span(PIIType.EMAIL, 0, 10, "a@test.com")], doc)

    strategy = AsyncMock()
    strategy.apply.return_value = doc

    await svc.anonymize("a@test.com", strategy=strategy, user_id=_USER_ID)

    assert len(repo.created) == 1
    entry = repo.created[0]
    assert entry.user_id == _USER_ID
    assert entry.strategy == "masking"
    assert entry.injection_attempt is False
    assert entry.detectors_used == ["mock"]


async def test_anonymize_source_hash_comes_from_doc_source_id() -> None:
    import hashlib

    content = "a@test.com"
    expected_hash = hashlib.sha256(content.encode()).hexdigest()
    doc = AnonymizedDocument(source_id=expected_hash, content="[EMAIL_1]", strategy="masking")
    svc, repo = _make_service([], doc)

    strategy = AsyncMock()
    strategy.apply.return_value = doc

    await svc.anonymize(content, strategy=strategy, user_id=_USER_ID)

    entry = repo.created[0]
    assert entry.source_hash == doc.source_id


async def test_anonymize_returns_strategy_result() -> None:
    doc = AnonymizedDocument(
        source_id="deadbeef",
        content="[NIR_1]",
        strategy="masking",
        pii_count={PIIType.NIR: 1},
    )
    svc, _ = _make_service([_span(PIIType.NIR, 0, 15, "185067505600132")], doc)

    strategy = AsyncMock()
    strategy.apply.return_value = doc

    result = await svc.anonymize("185067505600132", strategy=strategy, user_id=_USER_ID)

    assert result.source_id == "deadbeef"
    assert result.content == "[NIR_1]"
    assert result.pii_count == {PIIType.NIR: 1}


async def test_anonymize_returns_doc_even_if_audit_fails() -> None:
    """Mode dégradé : un échec de persistance de l'audit ne bloque pas la réponse."""
    doc = AnonymizedDocument(source_id="x", content="[EMAIL_1]", strategy="masking")

    class FailingAuditRepository:
        async def create(self, entry: AuditEntry) -> None:
            raise PersistenceError("BDD indisponible")

        async def find_all(self, **_: object) -> list[AuditEntry]:
            return []

    detection = AsyncMock()
    detection.detect_all.return_value = DetectionResult(spans=())
    detection.detector_names = MagicMock(return_value=["mock"])

    svc = AnonymizationService(
        detection_service=detection,
        audit_repository=FailingAuditRepository(),
    )
    strategy = AsyncMock()
    strategy.apply.return_value = doc

    result = await svc.anonymize("test@example.com", strategy=strategy, user_id=_USER_ID)

    assert result == doc


# ── Trace (POST /detect/trace) : même chaîne, sans audit ─────────────────────


async def test_trace_returns_detection_and_document_without_audit() -> None:
    span = _span(PIIType.EMAIL, 0, 10, "a@test.com")
    doc = AnonymizedDocument(source_id="abc123", content="[EMAIL_1]", strategy="masking")
    svc, repo = _make_service([span], doc)
    strategy = AsyncMock()
    strategy.apply.return_value = doc

    trace = await svc.trace("a@test.com", strategy=strategy, enabled_detectors=["regex"])

    assert trace.detection.spans == (span,)
    assert trace.document.content == "[EMAIL_1]"
    assert repo.created == []
    svc._detection_service.detect_all.assert_awaited_once_with(
        "a@test.com", enabled_detectors=["regex"]
    )


async def test_trace_propagates_injection_flag_to_strategy_and_document() -> None:
    doc = AnonymizedDocument(source_id="abc123", content="x", strategy="llm_direct_fallback")
    svc, _ = _make_service([], doc)
    svc._detection_service.detect_all.return_value = DetectionResult(injection_detected=True)
    strategy = AsyncMock()
    strategy.apply.return_value = doc

    trace = await svc.trace("x", strategy=strategy)

    strategy.apply.assert_awaited_once_with("x", [], injection_suspected=True)
    assert trace.document.injection_detected is True
