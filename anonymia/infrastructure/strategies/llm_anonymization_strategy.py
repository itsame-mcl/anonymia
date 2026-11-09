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
  est indisponible. La stratégie retourne alors "llm_direct_fallback" comme
  identifiant, visible dans l'audit et le tableau de bord superviseur.

Modèle de menace (différence clé avec F5) :
- En détection (F5) : LLM trompé → PII manquée dans la sortie de détection.
- En anonymisation (FO2) : LLM trompé → PII présente dans le document final
  supposé sûr à diffuser, ou texte arbitraire généré sur le quota de l'école.
  Conséquences bien plus graves, d'où le blocage sur simple suspicion.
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

        # Oracle = spans produits par le détecteur regex (confiance 1.0, non LLM)
        oracle_spans = [s for s in spans if s.detector_name == _REGEX_DETECTOR_NAME]

        # Comptage global des PII pour l'audit (tous détecteurs confondus)
        pii_count: dict[PIIType, int] = {}
        for span in spans:
            if span.type != PIIType.UNKNOWN:
                pii_count[span.type] = pii_count.get(span.type, 0) + 1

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
            return await self._fallback(content, oracle_spans, source_id, pii_count)

        # Appel LLM
        try:
            response = await self._client.complete(
                ANONYMIZATION_SYSTEM_PROMPT,
                build_anonymization_user_message(content),
                max_tokens=anonymization_max_tokens(content),
                purpose="anonymize",
            )
            raw_output = str(response.get("anonymized", ""))
        except LLMUnavailableError:
            logger.error("llm_anon_unavailable", extra={"source_hash": source_id})
            return await self._fallback(content, oracle_spans, source_id, pii_count)

        # Vérification : similarité avec la source + absence des PII oracle
        verification = self._output_verifier.verify(
            raw_output, content, oracle_spans, all_spans=list(spans)
        )

        if not verification.is_valid:
            logger.error(
                "llm_anon_verification_failed",
                extra={
                    "source_hash": source_id,
                    "reason": verification.reason,
                    "leak_types": sorted(set(verification.leaks)),
                    "length_ratio": round(verification.length_ratio, 2),
                    "preserved_ratio": round(verification.preserved_ratio, 2),
                    "novel_tokens": verification.novel_tokens,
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
        `leaks` contient les *types* des PII oracle qui ont causé l'échec de
        vérification (vide si le fallback a une autre cause).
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
