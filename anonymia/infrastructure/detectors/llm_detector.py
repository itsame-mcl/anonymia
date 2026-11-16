"""Détecteur de PII basé sur un LLM (F2 + F5).

Orchestre la chaîne : InjectionFilter → [JudgeLLM ∥ DetectLLM] → OutputVerifier.

Détecte les types à format libre non couverts par le RegexDetector :
PERSON, LOCATION, ORG, ADDRESS_FULL, DATE_OF_BIRTH (dans un contexte ambigu).

Mode dégradé : si le LLMClient lève LLMUnavailableError, l'exception est
propagée. DetectionService la capte via return_exceptions=True et continue
avec les résultats des autres détecteurs (regex seules).

Juge optionnel (FO3) : si un InjectionJudge est fourni, il est exécuté en
parallèle de la détection (asyncio.gather). Son verdict contribue à
`injection_detected` (en plus des résultats statiques de l'InjectionFilter)
dès lors que `is_adversarial` est vrai avec une confiance >= `judge_threshold`.
Le juge ne bloque jamais la détection elle-même ; en revanche
`injection_detected` est consommé en aval : audit (F4), pénalité de débit et
bascule forcée de l'anonymisation directe (FO2) sur le masquage.

Le détecteur est sans état : ce qu'il observe sur l'injection est renvoyé par
`detect_with_report` (InjectionReport), pas mémorisé entre deux appels.
"""

import asyncio
import logging

from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.output_verifier import OutputVerifier
from anonymia.infrastructure.llm.prompt_templates import (
    SYSTEM_PROMPT,
    build_user_message,
    detection_max_tokens,
)
from anonymia.service.entities.injection import InjectionReport
from anonymia.service.entities.pii import PIISpan
from anonymia.service.interfaces.injection_judge import InjectionJudge
from anonymia.service.interfaces.llm_client import LLMClient

logger = logging.getLogger(__name__)


class LLMDetector:
    """Détecte les PII à format libre via un LLM avec sécurisation F5/FO3."""

    def __init__(
        self,
        client: LLMClient,
        injection_filter: InjectionFilter,
        output_verifier: OutputVerifier,
        judge: InjectionJudge | None = None,
        judge_threshold: float = 0.5,
    ) -> None:
        self._client = client
        self._filter = injection_filter
        self._verifier = output_verifier
        self._judge = judge
        self._judge_threshold = judge_threshold

    def name(self) -> str:
        return "llm"

    async def detect(self, content: str) -> list[PIISpan]:
        """Détecte les PII à format libre dans `content` (contrat PIIDetector)."""
        spans, _ = await self.detect_with_report(content)
        return spans

    async def detect_with_report(self, content: str) -> tuple[list[PIISpan], InjectionReport]:
        """Détecte les PII et rend compte des tentatives d'injection observées.

        Sans juge : InjectionFilter → LLMClient → OutputVerifier.
        Avec juge (FO3) : le juge et la détection partent en parallèle
        (asyncio.gather) — la latence est max(juge, détection), pas leur somme.
        """
        threats = self._filter.scan(content)
        completion = self._client.complete(
            SYSTEM_PROMPT,
            build_user_message(content),
            max_tokens=detection_max_tokens(content),
            purpose="detect",
        )
        if self._judge is None:
            raw, verdict = await completion, None
        else:
            raw, verdict = await asyncio.gather(completion, self._judge.judge(content))

        judge_positive = (
            verdict is not None
            and verdict.is_adversarial
            and verdict.confidence >= self._judge_threshold
        )
        if verdict is not None and verdict.is_adversarial:
            # `reason` est un texte libre produit par le modèle à partir du
            # contenu soumis : il n'est pas journalisé (injection de log, PII).
            logger.warning(
                "llm_judge_adversarial",
                extra={"confidence": verdict.confidence, "above_threshold": judge_positive},
            )

        spans = self._verifier.verify(raw, content, detector_name=self.name())
        report = InjectionReport(
            threats=tuple(threats),
            judge_verdict=verdict,
            detected=bool(threats) or judge_positive,
        )
        return spans, report
