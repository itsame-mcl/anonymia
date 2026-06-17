import hashlib
import uuid
from datetime import UTC, datetime
from uuid import UUID

from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.audit import AuditEntry
from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.interfaces.anonymization_strategy import AnonymizationStrategy
from anonymia.service.interfaces.audit_repository import AuditRepository


class AnonymizationService:
    """Orchestre la détection, l'anonymisation et la journalisation d'audit."""

    def __init__(
        self,
        detection_service: DetectionService,
        audit_repository: AuditRepository,
    ) -> None:
        self._detection_service = detection_service
        self._audit_repository = audit_repository

    async def anonymize(
        self,
        content: str,
        *,
        strategy: AnonymizationStrategy,
        user_id: UUID,
    ) -> AnonymizedDocument:
        spans = await self._detection_service.detect_all(content)
        doc = strategy.apply(content, spans)

        source_hash = hashlib.sha256(content.encode()).hexdigest()
        pii_summary = {pii_type.value: count for pii_type, count in doc.pii_count.items()}

        entry = AuditEntry(
            id=uuid.uuid4(),
            user_id=user_id,
            timestamp=datetime.now(UTC),
            source_hash=source_hash,
            pii_summary=pii_summary,
            detectors_used=self._detection_service.detector_names(),
            injection_attempt=False,
            strategy=doc.strategy,
        )
        await self._audit_repository.create(entry)

        return doc
