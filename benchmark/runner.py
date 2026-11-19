"""Assemblage des détecteurs et exécution sur le corpus.

Les détecteurs sont construits comme dans le composition root de l'API
(anonymia/presentation/dependencies.py), sans BDD ni authentification.

Chaque détecteur est lancé une seule fois par document, ici même, pour en
connaître séparément les spans, la durée et l'éventuel échec — le
DetectionService avale les exceptions (mode dégradé), ce qui ferait passer un
LLM injoignable pour un détecteur au rappel nul. La fusion est ensuite
obtenue en rejouant ces résultats dans le vrai DetectionService : le score
« fusion » mesure exactement la résolution des chevauchements de l'API.
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field

from anonymia.infrastructure.detectors.llm_detector import LLMDetector
from anonymia.infrastructure.detectors.regex_detector import RegexDetector
from anonymia.infrastructure.detectors.spacy_detector import SpacyDetector
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.llm_injection_judge import LLMInjectionJudge
from anonymia.infrastructure.llm.output_verifier import OutputVerifier
from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.injection import InjectionReport
from anonymia.service.entities.pii import PIISpan
from anonymia.service.interfaces.pii_detector import InjectionAwareDetector, PIIDetector
from anonymia.settings import Settings
from benchmark.corpus import CorpusDocument

logger = logging.getLogger(__name__)

AVAILABLE_DETECTORS = ("regex", "llm", "spacy")


def default_detectors(settings: Settings) -> list[str]:
    """Détecteurs actifs selon la configuration, comme au démarrage de l'API."""
    names = ["regex"]
    if settings.llm_enabled:
        names.append("llm")
    if settings.spacy_enabled:
        names.append("spacy")
    return names


def build_detectors(names: list[str], settings: Settings) -> list[PIIDetector]:
    """Instancie les détecteurs demandés.

    Raises:
        ValueError: détecteur inconnu, ou demandé sans être configuré.
    """
    detectors: list[PIIDetector] = []
    for name in names:
        match name:
            case "regex":
                detectors.append(RegexDetector())
            case "llm":
                detectors.append(_build_llm_detector(settings))
            case "spacy":
                detectors.append(_build_spacy_detector())
            case _:
                raise ValueError(
                    f"Détecteur inconnu : {name!r} (attendus : {', '.join(AVAILABLE_DETECTORS)})."
                )
    return detectors


def _build_llm_detector(settings: Settings) -> PIIDetector:
    if not settings.llm_enabled:
        raise ValueError("Le détecteur 'llm' requiert LLM_ENABLED=true (voir .env.example).")
    if not settings.llm_api_key.get_secret_value() or not settings.llm_model:
        raise ValueError(
            "Le détecteur 'llm' requiert LLM_API_KEY et LLM_MODEL non vides "
            "(LLM_API_KEY=ollama pour Ollama local)."
        )
    from anonymia.infrastructure.llm.llm_provider_client import LLMProviderClient

    client = LLMProviderClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        max_output_tokens=settings.llm_max_output_tokens,
    )
    return LLMDetector(
        client=client,
        injection_filter=InjectionFilter(),
        output_verifier=OutputVerifier(),
        judge=LLMInjectionJudge(client=client),
        judge_threshold=settings.injection_judge_threshold,
    )


def _build_spacy_detector() -> PIIDetector:
    try:
        import spacy

        return SpacyDetector(nlp=spacy.load("fr_core_news_lg"))
    except (ImportError, OSError) as exc:
        raise ValueError(
            "Le détecteur 'spacy' requiert spaCy et fr_core_news_lg (uv sync --extra nlp)."
        ) from exc


@dataclass(frozen=True, slots=True, kw_only=True)
class DetectorRun:
    """Ce qu'un détecteur a produit sur un document."""

    spans: tuple[PIISpan, ...] = ()
    report: InjectionReport | None = None
    seconds: float = 0.0
    error: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentRun:
    """Résultats bruts de tous les détecteurs, et leur fusion, sur un document."""

    document: CorpusDocument
    by_detector: dict[str, DetectorRun] = field(default_factory=dict)
    fused: tuple[PIISpan, ...] = ()
    injection_detected: bool = False


class _Replay:
    """Détecteur qui restitue un résultat déjà calculé (pour la fusion)."""

    def __init__(self, name: str, run: DetectorRun) -> None:
        self._name = name
        self._run = run

    def name(self) -> str:
        return self._name

    async def detect(self, content: str) -> list[PIISpan]:
        return list(self._run.spans)

    async def detect_with_report(self, content: str) -> tuple[list[PIISpan], InjectionReport]:
        return list(self._run.spans), self._run.report or InjectionReport()


async def _run_detector(detector: PIIDetector, content: str) -> DetectorRun:
    started = time.perf_counter()
    try:
        if isinstance(detector, InjectionAwareDetector):
            spans, report = await detector.detect_with_report(content)
        else:
            spans, report = await detector.detect(content), None
    except Exception as exc:  # l'échec est un résultat du benchmark, pas une erreur
        logger.warning("Détecteur '%s' en échec : %s", detector.name(), exc)
        return DetectorRun(seconds=time.perf_counter() - started, error=repr(exc))
    return DetectorRun(spans=tuple(spans), report=report, seconds=time.perf_counter() - started)


async def run_document(document: CorpusDocument, detectors: list[PIIDetector]) -> DocumentRun:
    """Lance les détecteurs en parallèle sur un document, puis fusionne."""
    runs = await asyncio.gather(*(_run_detector(d, document.content) for d in detectors))
    by_detector = {d.name(): run for d, run in zip(detectors, runs, strict=True)}
    fusion = DetectionService(
        detectors=[_Replay(name, run) for name, run in by_detector.items() if run.error is None]
    )
    result = await fusion.detect_all(document.content)
    return DocumentRun(
        document=document,
        by_detector=by_detector,
        fused=result.spans,
        injection_detected=result.injection_detected,
    )


async def run_corpus(
    documents: list[CorpusDocument],
    detectors: list[PIIDetector],
    concurrency: int = 4,
) -> list[DocumentRun]:
    """Traite tout le corpus ; `concurrency` borne les documents traités en parallèle.

    La borne protège le fournisseur LLM (et le quota) : un document déclenche
    jusqu'à deux appels (détection, juge).
    """
    semaphore = asyncio.Semaphore(concurrency)

    async def bounded(document: CorpusDocument) -> DocumentRun:
        async with semaphore:
            run = await run_document(document, detectors)
            logger.info("Document %s traité.", document.doc_id)
            return run

    return list(await asyncio.gather(*(bounded(d) for d in documents)))
