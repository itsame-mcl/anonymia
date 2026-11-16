"""Stratégie d'anonymisation directe par LLM (FO2).

Le LLM reçoit le document complet et produit en une étape le texte anonymisé,
en substituant chaque PII par un équivalent fictif cohérent — sans passer
par la phase de détection + substitution déterministe.

Sécurité :
- Toute suspicion d'injection — patterns de l'InjectionFilter sur l'entrée,
  ou verdict adversarial du juge (FO3) transmis par la détection via
  `injection_suspected` — force le fallback masquage : le texte libre d'un
  LLM potentiellement manipulé n'est jamais renvoyé à l'appelant.
- Vérification post-LLM (LLMAnonymizationVerifier) : similarité structurelle
  avec la source (le texte hors PII doit être conservé, la génération bornée)
  et absence des PII oracle (regex, confiance 1.0).
- Fallback automatique sur masquage si la vérification échoue ou si le LLM
  est indisponible. Le document porte alors strategy="llm_direct_fallback" et
  used_fallback=True, visibles dans l'audit et le tableau de bord superviseur ;
  `leaks` liste les *types* des PII oracle à l'origine d'un échec de vérification.

Modèle de menace (différence clé avec F5) :
- En détection (F5) : LLM trompé → PII manquée dans la sortie de détection.
- En anonymisation (FO2) : LLM trompé → PII présente dans le document final
  supposé sûr à diffuser, ou texte arbitraire généré sur le quota de l'école.
  Conséquences bien plus graves, d'où le blocage sur simple suspicion.
"""

import hashlib
import logging
from collections import Counter

from anonymia.infrastructure.detectors.regex_detector import DETECTOR_NAME as _REGEX_DETECTOR_NAME
from anonymia.infrastructure.llm.anonymization_output_verifier import (
    LLMAnonymizationVerifier,
)
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.prompt_templates import (
    ANONYMIZATION_SYSTEM_PROMPT,
    anonymization_max_tokens,
    build_anonymization_user_message,
)
from anonymia.infrastructure.strategies.masking_strategy import MaskingStrategy
from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.entities.pii import PIISpan, PIIType
from anonymia.service.exceptions import LLMUnavailableError
from anonymia.service.interfaces.llm_client import LLMClient

FALLBACK_STRATEGY_NAME: str = "llm_direct_fallback"

logger = logging.getLogger(__name__)


class LLMAnonymizationStrategy:
    """Anonymise directement par LLM, avec vérification oracle et fallback masquage."""

    def __init__(
        self,
        client: LLMClient,
        injection_filter: InjectionFilter,
        output_verifier: LLMAnonymizationVerifier,
    ) -> None:
        self._client = client
        self._injection_filter = injection_filter
        self._output_verifier = output_verifier

    def name(self) -> str:
        return "llm_direct"

    async def apply(
        self,
        content: str,
        spans: list[PIISpan],
        *,
        injection_suspected: bool = False,
    ) -> AnonymizedDocument:
        source_id = hashlib.sha256(content.encode()).hexdigest()
        # Comptage des PII pour l'audit (tous détecteurs confondus).
        pii_count = dict(Counter(s.type for s in spans if s.type != PIIType.UNKNOWN))
        # Oracle = spans du détecteur regex (confiance 1.0, indépendants du LLM).
        oracle_spans = [s for s in spans if s.detector_name == _REGEX_DETECTOR_NAME]

        async def fallback(leaks: list[str] | None = None) -> AnonymizedDocument:
            """Masquage de secours, sur les seules détections regex."""
            masked = await MaskingStrategy().apply(content, oracle_spans)
            return AnonymizedDocument(
                source_id=source_id,
                content=masked.content,
                strategy=FALLBACK_STRATEGY_NAME,
                pii_count=pii_count,
                used_fallback=True,
                leaks=leaks or [],
            )

        # Suspicion d'injection (filtre statique ici, ou juge en amont) :
        # on ne confie pas la réécriture à un LLM potentiellement manipulé.
        threats = self._injection_filter.scan(content)
        if threats or injection_suspected:
            logger.warning(
                "llm_anon_blocked_on_injection",
                extra={
                    "threats": threats,
                    "judge_flagged": injection_suspected,
                    "source_hash": source_id,
                },
            )
            return await fallback()

        try:
            response = await self._client.complete(
                ANONYMIZATION_SYSTEM_PROMPT,
                build_anonymization_user_message(content),
                max_tokens=anonymization_max_tokens(content),
                purpose="anonymize",
            )
        except LLMUnavailableError:
            logger.error("llm_anon_unavailable", extra={"source_hash": source_id})
            return await fallback()
        output = str(response.get("anonymized", ""))

        # Similarité avec la source + absence des PII oracle.
        verification = self._output_verifier.verify(output, content, oracle_spans, all_spans=spans)
        if not verification.is_valid:
            # Types et mesures seulement : ni le texte des PII ni la sortie du LLM.
            logger.error(
                "llm_anon_verification_failed",
                extra={
                    "source_hash": source_id,
                    "reason": verification.reason,
                    "leak_types": sorted(set(verification.leaks)),
                    **verification.metrics,
                },
            )
            return await fallback(leaks=verification.leaks)

        return AnonymizedDocument(
            source_id=source_id,
            content=output,
            strategy=self.name(),
            pii_count=pii_count,
        )
