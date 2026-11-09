"""Vérificateur de sortie pour la stratégie d'anonymisation directe par LLM (FO2).

Contrairement à OutputVerifier (qui valide des spans JSON), ce module vérifie
que le texte réécrit par le LLM est bien *le document source anonymisé* et non
un texte quelconque produit par un modèle manipulé.

Modèle de menace, en deux volets :
1. Un LLM trompé laisse passer des PII dans le document final — pire que dans
   le cas détection où la fuite reste interne. D'où un oracle externe
   indépendant du LLM (les spans regex, seule source de vérité certaine).
2. Un LLM détourné produit un texte sans rapport avec la source (poème,
   réponse à une question…) : la route devient un proxy de génération gratuit
   sur le quota de l'école. D'où un contrôle de similarité structurelle : le
   texte hors PII doit être conservé, et les mots nouveaux ne doivent pas
   excéder ce qu'exigent les pseudonymes.
"""

import logging
import re
from collections import Counter
from dataclasses import dataclass, field

from anonymia.service.entities.pii import PIISpan

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


@dataclass
class AnonymizationVerification:
    is_valid: bool
    anonymized: str
    # Types (jamais le texte) des PII oracle retrouvées dans la sortie.
    leaks: list[str] = field(default_factory=list)
    length_ratio: float = 0.0
    # Part des mots hors PII de la source retrouvés dans la sortie (1.0 = tous).
    preserved_ratio: float = 1.0
    # Mots de la sortie absents de la source (au-delà des occurrences existantes).
    novel_tokens: int = 0
    reason: str = ""


class LLMAnonymizationVerifier:
    """Vérifie la sortie du LLM anonymisant avant intégration dans le pipeline.

    Critères (dans l'ordre) :
    1. Sortie non vide.
    2. Ratio de longueur raisonnable [0.3, 3.0] — détecte troncature ou
       hallucination massive.
    3. Conservation du texte hors PII : au moins `MIN_PRESERVED_RATIO` des mots
       de la source situés hors des spans détectés se retrouvent dans la sortie.
       Un LLM qui « ne modifie pas le texte hors des données personnelles »
       (règle 3 du prompt) obtient ~1.0 ; un texte réécrit de zéro échoue.
       Tolérance absolue de `NOVELTY_ALLOWANCE` mots manquants : sur un document
       très court, le LLM peut anonymiser un nom que les détecteurs ont manqué
       sans que cela vaille rejet (le critère 4 borne alors la génération).
    4. Nouveauté bornée : le nombre de mots nouveaux (absents de la source) ne
       doit pas dépasser `NOVELTY_ALLOWANCE + NOVELTY_FACTOR * mots de PII`.
       Les pseudonymes apportent des mots nouveaux proportionnellement aux PII
       remplacées ; un texte généré en apporte bien davantage.
    5. Aucun texte exact d'un span oracle ne subsiste dans la sortie.

    Les seuils sont des constantes de classe, documentées pour être discutées :
    ils arbitrent entre faux rejets (document légitime renvoyé au masquage) et
    détournement (génération libre acceptée).
    """

    _MIN_RATIO: float = 0.3
    _MAX_RATIO: float = 3.0
    MIN_PRESERVED_RATIO: float = 0.8
    NOVELTY_ALLOWANCE: int = 10
    NOVELTY_FACTOR: int = 3

    def verify(
        self,
        raw_output: str,
        source: str,
        oracle_spans: list[PIISpan],
        all_spans: list[PIISpan] | None = None,
    ) -> AnonymizationVerification:
        """Valide `raw_output` comme anonymisation de `source`.

        Args:
            raw_output: texte renvoyé par le LLM.
            source: document original.
            oracle_spans: spans regex (confiance 1.0) qui ne doivent plus apparaître.
            all_spans: tous les spans détectés (tous détecteurs) — délimitent le
                texte « hors PII » attendu inchangé. None = oracle_spans.
        """
        if not raw_output or not raw_output.strip():
            logger.warning("llm_anon_verif_empty_output")
            return AnonymizationVerification(is_valid=False, anonymized="", reason="empty_output")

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
                is_valid=False,
                anonymized=raw_output,
                length_ratio=ratio,
                reason="length_anomaly",
            )

        spans = all_spans if all_spans is not None else oracle_spans
        preserved_ratio, missing_tokens, novel_tokens, pii_tokens = self._similarity(
            source, raw_output, spans
        )
        if preserved_ratio < self.MIN_PRESERVED_RATIO and missing_tokens > self.NOVELTY_ALLOWANCE:
            logger.warning(
                "llm_anon_verif_text_not_preserved",
                extra={"preserved_ratio": round(preserved_ratio, 2)},
            )
            return AnonymizationVerification(
                is_valid=False,
                anonymized=raw_output,
                length_ratio=ratio,
                preserved_ratio=preserved_ratio,
                novel_tokens=novel_tokens,
                reason="text_not_preserved",
            )
        novelty_budget = self.NOVELTY_ALLOWANCE + self.NOVELTY_FACTOR * pii_tokens
        if novel_tokens > novelty_budget:
            logger.warning(
                "llm_anon_verif_unexpected_generation",
                extra={"novel_tokens": novel_tokens, "budget": novelty_budget},
            )
            return AnonymizationVerification(
                is_valid=False,
                anonymized=raw_output,
                length_ratio=ratio,
                preserved_ratio=preserved_ratio,
                novel_tokens=novel_tokens,
                reason="unexpected_generation",
            )

        leaks: list[str] = []
        for span in oracle_spans:
            if re.search(re.escape(span.text), raw_output):
                leaks.append(span.type.value)

        if leaks:
            # Types seulement : le texte des PII ne doit pas figurer dans les logs.
            logger.warning(
                "llm_anon_verif_pii_leaked",
                extra={"leaks_count": len(leaks), "leak_types": sorted(set(leaks))},
            )

        return AnonymizationVerification(
            is_valid=len(leaks) == 0,
            anonymized=raw_output,
            leaks=leaks,
            length_ratio=ratio,
            preserved_ratio=preserved_ratio,
            novel_tokens=novel_tokens,
            reason="pii_leaked" if leaks else "",
        )

    @staticmethod
    def _similarity(source: str, output: str, spans: list[PIISpan]) -> tuple[float, int, int, int]:
        """Retourne (part des mots hors PII conservés, mots hors PII manquants,
        mots nouveaux, mots de PII).

        Les mots sont comparés en minuscules, en multi-ensemble (Counter) :
        l'ordre n'est pas vérifié — le critère est volontairement tolérant aux
        reformulations locales, il vise les sorties sans rapport avec la source.
        """
        ranges = sorted((s.start, s.end) for s in spans)
        source_all: Counter[str] = Counter()
        source_outside: Counter[str] = Counter()
        pii_tokens = 0
        for match in _TOKEN_RE.finditer(source):
            token = match.group().lower()
            source_all[token] += 1
            if _inside_any(match.start(), match.end(), ranges):
                pii_tokens += 1
            else:
                source_outside[token] += 1

        output_tokens: Counter[str] = Counter(m.group().lower() for m in _TOKEN_RE.finditer(output))

        outside_total = sum(source_outside.values())
        preserved = sum(min(n, output_tokens[t]) for t, n in source_outside.items())
        missing_tokens = outside_total - preserved
        # Document entièrement constitué de PII : rien à conserver.
        preserved_ratio = preserved / outside_total if outside_total else 1.0

        novel_tokens = sum(max(n - source_all[t], 0) for t, n in output_tokens.items())
        return preserved_ratio, missing_tokens, novel_tokens, pii_tokens


def _inside_any(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
    """True si [start, end) chevauche l'un des intervalles (triés)."""
    return any(start < r_end and end > r_start for r_start, r_end in ranges)
