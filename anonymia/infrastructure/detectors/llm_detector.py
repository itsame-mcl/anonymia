"""Détecteur de PII basé sur un LLM (F2 + F5).

Orchestre la chaîne : InjectionFilter → PromptTemplate → LLMClient → OutputVerifier.

Détecte les types à format libre non couverts par le RegexDetector :
PERSON, LOCATION, ORG, ADDRESS_FULL, DATE_OF_BIRTH (dans un contexte ambigu).

Mode dégradé : si le LLMClient lève LLMUnavailableError, l'exception est
propagée. DetectionService la capte via return_exceptions=True et continue
avec les résultats des autres détecteurs (regex seules).

Note d'implémentation : `_injection_detected` est un état request-scoped.
LLMDetector est instancié à chaque requête (via get_detection_service),
ce qui garantit qu'il n'y a pas de pollution entre requêtes concurrentes.
"""

import logging

from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.output_verifier import OutputVerifier
from anonymia.infrastructure.llm.prompt_templates import SYSTEM_PROMPT, build_user_message
from anonymia.service.entities.pii import PIISpan
from anonymia.service.interfaces.llm_client import LLMClient

logger = logging.getLogger(__name__)


class LLMDetector:
    """Détecte les PII à format libre via un LLM avec sécurisation F5."""

    def __init__(
        self,
        client: LLMClient,
        injection_filter: InjectionFilter,
        output_verifier: OutputVerifier,
    ) -> None:
        self._client = client
        self._filter = injection_filter
        self._verifier = output_verifier
        self._injection_detected: bool | None = None

    def name(self) -> str:
        return "llm"

    def injection_detected(self) -> bool:
        """True si la dernière détection a repéré une tentative d'injection."""
        if self._injection_detected is None:
            raise RuntimeError("injection_detected() appelé avant detect()")
        return self._injection_detected

    async def detect(self, content: str) -> list[PIISpan]:
        """Détecte les PII à format libre dans `content`.

        Étapes (cf. diagramme de séquence E.2 du guide) :
        1. Pré-filtrage injection (F5) — journalise les menaces, ne bloque pas.
        2. Construction du prompt avec double rappel.
        3. Appel LLM — lève LLMUnavailableError si le service est injoignable.
        4. Vérification de la sortie (F5) — rejette les spans invalides.
        """
        threats = self._filter.scan(content)
        self._injection_detected = bool(threats)

        user_message = build_user_message(content)
        raw = await self._client.complete(SYSTEM_PROMPT, user_message)

        return self._verifier.verify(raw, content, detector_name=self.name())
