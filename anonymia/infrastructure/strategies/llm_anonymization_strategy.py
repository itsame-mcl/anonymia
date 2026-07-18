"""Stratégie d'anonymisation directe par LLM (FO2).

Le LLM reçoit le document complet et produit en une étape le texte anonymisé,
en substituant chaque PII par un équivalent fictif cohérent — sans passer
par la phase de détection + substitution déterministe.

Sécurité :
- InjectionFilter appliqué sur l'entrée (même défense qu'en F5).
- Vérification oracle post-LLM : les PII détectées par regex (confiance 1.0)
  ne doivent plus apparaître dans la sortie LLM.
- Fallback automatique sur masquage si la vérification échoue ou si le LLM
  est indisponible. La stratégie retourne alors "llm_direct_fallback" comme
  identifiant, visible dans l'audit et le tableau de bord superviseur.

Modèle de menace (différence clé avec F5) :
- En détection (F5) : LLM trompé → PII manquée dans la sortie de détection.
- En anonymisation (FO2) : LLM trompé → PII présente dans le document final
  supposé sûr à diffuser. Conséquence bien plus grave, d'où un rôle élevé
  de l'InjectionFilter et de la vérification oracle.
"""
import hashlib
import logging

from anonymia.infrastructure.detectors.regex_detector import DETECTOR_NAME as _REGEX_DETECTOR_NAME
from anonymia.infrastructure.llm.anonymization_output_verifier import (
    LLMAnonymizationVerifier,
)
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.prompt_templates import (
    ANONYMIZATION_SYSTEM_PROMPT,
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

    async def apply(self, content: str, spans: list[PIISpan]) -> AnonymizedDocument:
        source_id = hashlib.sha256(content.encode()).hexdigest()

        # Filtre d'injection : même protection qu'en F5
        threats = self._injection_filter.scan(content)
        if threats:
            logger.warning(
                "llm_anon_injection_attempt",
                extra={"threats": threats, "source_id": source_id},
            )

        # Oracle = spans produits par le détecteur regex (confiance 1.0, non LLM)
        oracle_spans = [s for s in spans if s.detector_name == _REGEX_DETECTOR_NAME]

        # Comptage global des PII pour l'audit (tous détecteurs confondus)
        pii_count: dict[PIIType, int] = {}
        for span in spans:
            if span.type != PIIType.UNKNOWN:
                pii_count[span.type] = pii_count.get(span.type, 0) + 1

        # Appel LLM
        try:
            response = await self._client.complete(
                ANONYMIZATION_SYSTEM_PROMPT,
                build_anonymization_user_message(content),
            )
            raw_output = str(response.get("anonymized", ""))
        except LLMUnavailableError:
            logger.error("llm_anon_unavailable", extra={"source_id": source_id})
            return await self._fallback(content, oracle_spans, source_id, pii_count)

        # Vérification oracle
        verification = self._output_verifier.verify(raw_output, content, oracle_spans)

        if not verification.is_valid:
            logger.error(
                "llm_anon_verification_failed",
                extra={
                    "source_id": source_id,
                    "leaks": verification.leaks,
                    "length_ratio": verification.length_ratio,
                },
            )
            return await self._fallback(
                content, oracle_spans, source_id, pii_count, leaks=verification.leaks
            )

        return AnonymizedDocument(
            source_id=source_id,
            content=verification.anonymized,
            strategy=self.name(),
            pii_count=pii_count,
        )

    async def _fallback(
        self,
        content: str,
        oracle_spans: list[PIISpan],
        source_id: str,
        pii_count: dict[PIIType, int],
        leaks: list[str] | None = None,
    ) -> AnonymizedDocument:
        """Masquage de secours sur les seules détections regex.

        Retourne strategy='llm_direct_fallback' et used_fallback=True pour
        visibilité dans l'audit et le tableau de bord superviseur.
        `leaks` contient les PII oracle qui ont causé l'échec de vérification
        (vide si le fallback est dû à une indisponibilité LLM).
        """
        fallback_doc = await MaskingStrategy().apply(content, oracle_spans)
        return AnonymizedDocument(
            source_id=source_id,
            content=fallback_doc.content,
            strategy=FALLBACK_STRATEGY_NAME,
            pii_count=pii_count,
            used_fallback=True,
            leaks=leaks or [],
        )
