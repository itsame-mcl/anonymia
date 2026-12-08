import asyncio
import logging

from anonymia.service.entities.detection_result import DetectionResult
from anonymia.service.entities.injection import InjectionReport, JudgeVerdict
from anonymia.service.entities.pii import PIISpan
from anonymia.service.interfaces.pii_detector import InjectionAwareDetector, PIIDetector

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
            DetectionResult contenant les spans fusionnés et le signalement
            d'injection (flag, patterns, verdict du juge) des détecteurs qui
            en produisent un.
        """
        detectors = (
            [d for d in self._detectors if d.name() in enabled_detectors]
            if enabled_detectors is not None
            else self._detectors
        )
        if not detectors:
            return DetectionResult()

        results = await asyncio.gather(
            *(self._run(d, content) for d in detectors),
            return_exceptions=True,
        )

        spans: list[PIISpan] = []
        injection = False
        threats: list[str] = []
        verdict: JudgeVerdict | None = None
        for detector, result in zip(detectors, results, strict=True):
            if isinstance(result, BaseException):
                # Type d'erreur seulement : un message d'exception pourrait
                # reprendre un extrait du document.
                logger.warning(
                    "detector_failed",
                    extra={"detector": detector.name(), "error_type": type(result).__name__},
                )
                continue
            detector_spans, report = result
            spans.extend(detector_spans)
            if report is not None:
                injection = injection or report.detected
                threats.extend(report.threats)
                verdict = verdict or report.judge_verdict
        return DetectionResult(
            spans=tuple(_resolve_overlaps(spans)),
            raw_spans=tuple(sorted(spans, key=lambda s: s.start)),
            injection_detected=injection,
            injection_threats=tuple(threats),
            judge_verdict=verdict,
        )

    @staticmethod
    async def _run(
        detector: PIIDetector, content: str
    ) -> tuple[list[PIISpan], InjectionReport | None]:
        """Lance un détecteur ; seuls les InjectionAwareDetector fournissent un rapport."""
        if isinstance(detector, InjectionAwareDetector):
            return await detector.detect_with_report(content)
        return await detector.detect(content), None
