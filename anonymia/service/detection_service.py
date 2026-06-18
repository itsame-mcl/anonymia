import asyncio
import logging

from anonymia.service.entities.detection_result import DetectionResult
from anonymia.service.entities.pii import PIISpan
from anonymia.service.interfaces.injection_judge import JudgeVerdict
from anonymia.service.interfaces.pii_detector import PIIDetector

logger = logging.getLogger(__name__)


def _resolve_overlaps(spans: list[PIISpan]) -> list[PIISpan]:
    """Résout les chevauchements entre spans par confiance décroissante.

    Algorithme glouton : les spans sont triés par position de début (puis
    confiance décroissante pour les ex-aequo). On conserve le premier span
    rencontré à chaque position ; si le span suivant chevauche le dernier
    conservé, on garde celui qui a la confiance la plus haute.

    Valeur pédagogique : illustre qu'un algorithme glouton simple est suffisant
    ici — la complexité d'un algorithme optimal n'est pas justifiée.
    """
    if not spans:
        return []

    ordered = sorted(spans, key=lambda s: (s.start, -s.confidence))
    result: list[PIISpan] = [ordered[0]]

    for span in ordered[1:]:
        last = result[-1]
        if span.start < last.end:
            if span.confidence > last.confidence:
                result[-1] = span
        else:
            result.append(span)

    return result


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

    def has_llm(self) -> bool:
        """True si au moins un détecteur LLM (avec trace) est configuré."""
        return any(
            hasattr(d, "injection_threats") and hasattr(d, "judge_verdict")
            for d in self._detectors
        )

    def get_llm_trace(self) -> tuple[list[str], JudgeVerdict | None]:
        """Retourne la trace de sécurité du détecteur LLM après detect_all().

        Utilise le duck typing : fonctionne avec tout détecteur exposant
        `injection_threats()` et `judge_verdict()`, sans importer LLMDetector.
        Retourne ([], None) si aucun détecteur LLM n'est présent.
        """
        for d in self._detectors:
            if hasattr(d, "injection_threats") and hasattr(d, "judge_verdict"):
                return d.injection_threats(), d.judge_verdict()
        return [], None

    async def detect_all(
        self,
        content: str,
        enabled_detectors: list[str] | None = None,
    ) -> DetectionResult:
        """Lance tous les détecteurs en parallèle et fusionne les spans.

        Mode dégradé : si un détecteur lève une exception, son résultat est
        ignoré et les autres continuent. Le pipeline ne s'arrête jamais sur
        une défaillance partielle.

        Overlaps : quand deux détecteurs trouvent la même zone, le span avec
        la confiance la plus haute est conservé (résolution gloutonne).

        enabled_detectors : si fourni, seuls les détecteurs dont le nom est
        dans cette liste sont invoqués. None = tous les détecteurs actifs.

        Returns:
            DetectionResult contenant les spans fusionnés et un flag
            `injection_detected` agrégé sur tous les détecteurs.
        """
        detectors = (
            [d for d in self._detectors if d.name() in enabled_detectors]
            if enabled_detectors is not None
            else self._detectors
        )
        if not detectors:
            return DetectionResult()

        results = await asyncio.gather(
            *(d.detect(content) for d in detectors),
            return_exceptions=True,
        )

        spans: list[PIISpan] = []
        for detector, result in zip(detectors, results, strict=True):
            if isinstance(result, Exception):
                logger.warning(
                    "Détecteur '%s' en échec : %s — résultats ignorés.",
                    detector.name(),
                    result,
                )
            else:
                spans.extend(result)

        injection = any(
            d.injection_detected()
            for d in detectors
            if hasattr(d, "injection_detected")
        )
        raw = tuple(sorted(spans, key=lambda s: s.start))
        return DetectionResult(
            spans=tuple(_resolve_overlaps(spans)),
            raw_spans=raw,
            injection_detected=injection,
        )
