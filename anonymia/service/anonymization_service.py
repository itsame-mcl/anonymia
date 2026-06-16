from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.interfaces.anonymization_strategy import AnonymizationStrategy


class AnonymizationService:
    """Orchestre la détection puis l'application de la stratégie d'anonymisation."""

    def __init__(
        self,
        detection_service: DetectionService,
        strategy: AnonymizationStrategy,
    ) -> None:
        self._detection_service = detection_service
        self._strategy = strategy

    async def anonymize(self, content: str) -> AnonymizedDocument:
        spans = await self._detection_service.detect_all(content)
        return self._strategy.apply(content, spans)
