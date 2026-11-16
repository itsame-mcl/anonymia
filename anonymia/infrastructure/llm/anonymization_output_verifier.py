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

import re
from collections import Counter
from dataclasses import dataclass, field

from anonymia.service.entities.pii import PIISpan

_WORD_RE = re.compile(r"\w+")


@dataclass(frozen=True, slots=True, kw_only=True)
class AnonymizationVerification:
    """Résultat de la vérification : valide, ou rejeté pour une raison nommée."""

    is_valid: bool
    # Critère en échec ("" si valide) : empty_output, length_anomaly,
    # text_not_preserved, unexpected_generation ou pii_leaked.
    reason: str = ""
    # Types (jamais le texte) des PII oracle retrouvées dans la sortie.
    leaks: list[str] = field(default_factory=list)
    # Mesures ayant motivé le rejet — des nombres seulement, journalisables.
    metrics: dict[str, float] = field(default_factory=dict)


class LLMAnonymizationVerifier:
    """Vérifie la sortie du LLM anonymisant avant intégration dans le pipeline.

    Critères (dans l'ordre) :
    1. Sortie non vide.
    2. Ratio de longueur sortie/source dans [MIN_LENGTH_RATIO, MAX_LENGTH_RATIO]
       — détecte troncature ou hallucination massive.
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

    MIN_LENGTH_RATIO: float = 0.3
    MAX_LENGTH_RATIO: float = 3.0
    MIN_PRESERVED_RATIO: float = 0.8
    NOVELTY_ALLOWANCE: int = 10
    NOVELTY_FACTOR: int = 3

    def verify(
        self,
        output: str,
        source: str,
        oracle_spans: list[PIISpan],
        all_spans: list[PIISpan] | None = None,
    ) -> AnonymizationVerification:
        """Valide `output` comme anonymisation de `source`.

        Args:
            output: texte renvoyé par le LLM.
            source: document original.
            oracle_spans: spans regex (confiance 1.0) qui ne doivent plus apparaître.
            all_spans: tous les spans détectés (tous détecteurs) — délimitent le
                texte « hors PII » attendu inchangé. None = oracle_spans.
        """
        if not output.strip():
            return _rejected("empty_output")

        length_ratio = len(output) / max(len(source), 1)
        if not self.MIN_LENGTH_RATIO <= length_ratio <= self.MAX_LENGTH_RATIO:
            return _rejected("length_anomaly", length_ratio=round(length_ratio, 2))

        # Comparaison en multi-ensembles de mots (Counter), en minuscules.
        # L'ordre des mots n'est pas vérifié : le critère tolère les
        # reformulations locales, il vise les sorties sans rapport avec la source.
        pii_spans = all_spans if all_spans is not None else oracle_spans
        source_words: Counter[str] = Counter()
        words_outside_pii: Counter[str] = Counter()
        for match in _WORD_RE.finditer(source):
            word = match.group().lower()
            source_words[word] += 1
            if not any(match.start() < s.end and match.end() > s.start for s in pii_spans):
                words_outside_pii[word] += 1
        output_words = Counter(m.group().lower() for m in _WORD_RE.finditer(output))

        # `&` garde, pour chaque mot, le plus petit des deux nombres d'occurrences.
        preserved = (words_outside_pii & output_words).total()
        missing = words_outside_pii.total() - preserved
        # Document entièrement constitué de PII : rien à conserver.
        preserved_ratio = (
            preserved / words_outside_pii.total() if words_outside_pii.total() else 1.0
        )
        if preserved_ratio < self.MIN_PRESERVED_RATIO and missing > self.NOVELTY_ALLOWANCE:
            return _rejected("text_not_preserved", preserved_ratio=round(preserved_ratio, 2))

        # `-` garde les occurrences de la sortie en excès par rapport à la source.
        novel_words = (output_words - source_words).total()
        pii_words = source_words.total() - words_outside_pii.total()
        novelty_budget = self.NOVELTY_ALLOWANCE + self.NOVELTY_FACTOR * pii_words
        if novel_words > novelty_budget:
            return _rejected(
                "unexpected_generation", novel_words=novel_words, novelty_budget=novelty_budget
            )

        leaks = [span.type.value for span in oracle_spans if span.text in output]
        if leaks:
            return AnonymizationVerification(is_valid=False, reason="pii_leaked", leaks=leaks)

        return AnonymizationVerification(is_valid=True)


def _rejected(reason: str, **metrics: float) -> AnonymizationVerification:
    return AnonymizationVerification(is_valid=False, reason=reason, metrics=metrics)
