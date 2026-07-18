"""Vérificateur de sortie pour la stratégie d'anonymisation directe par LLM (FO2).

Contrairement à OutputVerifier (qui valide des spans JSON), ce module vérifie
que le texte réécrit par le LLM ne contient plus les PII détectées par oracle
(le détecteur regex, seule source de vérité certaine).

Modèle de menace : un LLM trompé en mode anonymisation laisse passer des PII
dans le document final — pire que dans le cas détection où la fuite reste interne.
D'où la nécessité d'un oracle externe indépendant du LLM.
"""
import logging
import re
from dataclasses import dataclass, field

from anonymia.service.entities.pii import PIISpan

logger = logging.getLogger(__name__)


@dataclass
class AnonymizationVerification:
    is_valid: bool
    anonymized: str
    leaks: list[str] = field(default_factory=list)
    length_ratio: float = 0.0


class LLMAnonymizationVerifier:
    """Vérifie la sortie du LLM anonymisant avant intégration dans le pipeline.

    Critères (dans l'ordre) :
    1. Sortie non vide.
    2. Ratio de longueur raisonnable [0.3, 3.0] — détecte truncature ou hallucination
       massive (le LLM ne doit pas récrire le document de zéro).
    3. Aucun texte exact d'un span oracle ne subsiste dans la sortie (recherche
       littérale via re.escape pour gérer l'Unicode et la ponctuation).
    """

    _MIN_RATIO: float = 0.3
    _MAX_RATIO: float = 3.0

    def verify(
        self,
        raw_output: str,
        source: str,
        oracle_spans: list[PIISpan],
    ) -> AnonymizationVerification:
        if not raw_output or not raw_output.strip():
            logger.warning("llm_anon_verif_empty_output")
            return AnonymizationVerification(is_valid=False, anonymized="")

        ratio = len(raw_output) / max(len(source), 1)
        if ratio < self._MIN_RATIO or ratio > self._MAX_RATIO:
            logger.warning(
                "llm_anon_verif_length_anomaly",
                extra={
                    "ratio": round(ratio, 2),
                    "source_len": len(source),
                    "output_len": len(raw_output),
                },
            )
            return AnonymizationVerification(
                is_valid=False, anonymized=raw_output, length_ratio=ratio
            )

        leaks: list[str] = []
        for span in oracle_spans:
            if re.search(re.escape(span.text), raw_output):
                leaks.append(span.text)

        if leaks:
            logger.warning(
                "llm_anon_verif_pii_leaked",
                extra={"leaks_count": len(leaks)},
            )

        return AnonymizationVerification(
            is_valid=len(leaks) == 0,
            anonymized=raw_output,
            leaks=leaks,
            length_ratio=ratio,
        )
