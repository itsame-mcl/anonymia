import asyncio
import logging

from anonymia.service.entities.pii import PIISpan
from anonymia.service.interfaces.pii_detector import PIIDetector

logger = logging.getLogger(__name__)


class DetectionService:
    """Orchestre la détection PII sur plusieurs détecteurs en parallèle.

    Les détecteurs sont injectés au démarrage ; le service ne connaît que
    l'interface PIIDetector, jamais les implémentations concrètes.
    """

    def __init__(self, detectors: list[PIIDetector]) -> None:
        self._detectors = detectors

    def detector_names(self) -> list[str]:
        """Noms des détecteurs configurés, dans l'ordre d'exécution."""
        return [d.name() for d in self._detectors]

    async def detect_all(self, content: str) -> list[PIISpan]:
        """Lance tous les détecteurs en parallèle et fusionne les spans.

        Mode dégradé : si un détecteur lève une exception, son résultat est
        ignoré et les autres continuent. Le pipeline ne s'arrête jamais sur
        une défaillance partielle.

        Note YAGNI : les chevauchements inter-détecteurs sont ignorés pour
        l'instant (un seul détecteur en Sprint 2). La gestion sera ajoutée
        au Sprint 4 avec l'arrivée du LLMDetector.
        """
        if not self._detectors:
            return []

        results = await asyncio.gather(
            *(d.detect(content) for d in self._detectors),
            return_exceptions=True,
        )

        spans: list[PIISpan] = []
        for detector, result in zip(self._detectors, results, strict=True):
            if isinstance(result, Exception):
                logger.warning(
                    "Détecteur '%s' en échec : %s — résultats ignorés.",
                    detector.name(),
                    result,
                )
            else:
                spans.extend(result)

        return sorted(spans, key=lambda s: s.start)
