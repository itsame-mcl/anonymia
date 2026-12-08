import dataclasses
import logging
import uuid
from datetime import UTC, datetime
from uuid import UUID

from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.audit import AuditEntry
from anonymia.service.entities.document import AnonymizationTrace, AnonymizedDocument
from anonymia.service.exceptions import PersistenceError
from anonymia.service.interfaces.anonymization_strategy import AnonymizationStrategy
from anonymia.service.interfaces.audit_repository import AuditRepository

logger = logging.getLogger(__name__)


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
        """Détecte, anonymise et journalise le traitement (F3 + F4)."""
        trace = await self.trace(content, strategy=strategy)
        doc = trace.document

        entry = AuditEntry(
            id=uuid.uuid4(),
            user_id=user_id,
            timestamp=datetime.now(UTC),
            # Hash SHA-256 du document : le contenu brut n'est jamais stocké.
            source_hash=doc.source_id,
            pii_summary={pii_type.value: count for pii_type, count in doc.pii_count.items()},
            detectors_used=self._detection_service.detector_names(),
            injection_attempt=doc.injection_detected,
            strategy=doc.strategy,
        )
        # Mode dégradé : un échec de persistance de l'audit ne bloque pas la
        # réponse — le document anonymisé est retourné dans tous les cas.
        try:
            await self._audit_repository.create(entry)
        except PersistenceError:
            logger.error(
                "audit_write_failed",
                extra={"source_hash": entry.source_hash, "user_id": str(entry.user_id)},
            )

        return doc

    async def trace(
        self,
        content: str,
        *,
        strategy: AnonymizationStrategy,
        enabled_detectors: list[str] | None = None,
    ) -> AnonymizationTrace:
        """Même chaîne que `anonymize`, sans audit, avec le détail de la détection.

        Sert l'endpoint d'inspection superviseur (`POST /detect/trace`) ; c'est
        aussi l'étape commune à `anonymize`, qui garantit que la trace montre
        exactement ce que l'anonymisation fait.
        """
        detection = await self._detection_service.detect_all(
            content, enabled_detectors=enabled_detectors
        )
        doc = await strategy.apply(
            content,
            list(detection.spans),
            injection_suspected=detection.injection_detected,
        )
        doc = dataclasses.replace(doc, injection_detected=detection.injection_detected)
        return AnonymizationTrace(detection=detection, document=doc)
