"""Détecteur de PII basé sur un LLM (F2 + F5).

Orchestre la chaîne : InjectionFilter → [JudgeLLM ∥ DetectLLM] → OutputVerifier.

Détecte les types à format libre non couverts par le RegexDetector :
PERSON, LOCATION, ORG, ADDRESS_FULL, DATE_OF_BIRTH (dans un contexte ambigu).

Mode dégradé : si le LLMClient lève LLMUnavailableError, l'exception est
propagée. DetectionService la capte via return_exceptions=True et continue
avec les résultats des autres détecteurs (regex seules).

Juge optionnel (FO6) : si un InjectionJudge est fourni, il est exécuté en
parallèle de la détection (asyncio.gather). Le verdict du juge contribue à
`injection_detected` en plus des résultats statiques de l'InjectionFilter.
Le juge ne bloque jamais le pipeline — il enrichit seulement les métadonnées.

Note d'implémentation : `_injection_detected` est un état request-scoped.
LLMDetector est instancié à chaque requête (via get_detection_service),
ce qui garantit qu'il n'y a pas de pollution entre requêtes concurrentes.
"""

import asyncio
import logging

from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.output_verifier import OutputVerifier
from anonymia.infrastructure.llm.prompt_templates import SYSTEM_PROMPT, build_user_message
from anonymia.service.entities.pii import PIISpan
from anonymia.service.interfaces.injection_judge import InjectionJudge, JudgeVerdict
from anonymia.service.interfaces.llm_client import LLMClient

logger = logging.getLogger(__name__)


class LLMDetector:
    """Détecte les PII à format libre via un LLM avec sécurisation F5/FO6."""

    def __init__(
        self,
        client: LLMClient,
        injection_filter: InjectionFilter,
        output_verifier: OutputVerifier,
        judge: InjectionJudge | None = None,
    ) -> None:
        self._client = client
        self._filter = injection_filter
        self._verifier = output_verifier
        self._judge = judge
        self._injection_detected: bool | None = None
        self._injection_threats: list[str] = []
        self._judge_verdict: JudgeVerdict | None = None

    def name(self) -> str:
        return "llm"

    def injection_detected(self) -> bool:
        """True si la dernière détection a repéré une tentative d'injection."""
        if self._injection_detected is None:
            raise RuntimeError("injection_detected() appelé avant detect()")
        return self._injection_detected

    def injection_threats(self) -> list[str]:
        """Noms des patterns d'injection détectés par l'InjectionFilter."""
        return self._injection_threats

    def judge_verdict(self) -> JudgeVerdict | None:
        """Verdict du juge LLM, ou None si le juge n'est pas configuré."""
        return self._judge_verdict

    async def detect(self, content: str) -> list[PIISpan]:
        """Détecte les PII à format libre dans `content`.

        Sans juge (comportement par défaut) :
          InjectionFilter → LLMClient → OutputVerifier

        Avec juge (FO6, si `judge` fourni à la construction) :
          InjectionFilter → asyncio.gather(juge, détection) → OutputVerifier
          Le juge et la détection s'exécutent en parallèle : la latence totale
          est max(juge, détection) au lieu de leur somme.
        """
        static_threats = self._filter.scan(content)
        self._injection_threats = static_threats
        user_message = build_user_message(content)

        if self._judge is not None:
            judge_verdict, raw = await asyncio.gather(
                self._judge.judge(content),
                self._client.complete(SYSTEM_PROMPT, user_message),
            )
            self._judge_verdict = judge_verdict
            self._injection_detected = bool(static_threats) or judge_verdict.is_adversarial
            if judge_verdict.is_adversarial:
                logger.warning(
                    "llm_judge_adversarial",
                    extra={
                        "confidence": judge_verdict.confidence,
                        "reason": judge_verdict.reason,
                    },
                )
        else:
            raw = await self._client.complete(SYSTEM_PROMPT, user_message)
            self._judge_verdict = None
            self._injection_detected = bool(static_threats)

        return self._verifier.verify(raw, content, detector_name=self.name())
