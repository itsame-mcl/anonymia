"""Détecteur de PII basé sur des expressions régulières.

Implémente PIIDetector pour les types à format fixe :
EMAIL, PHONE, NIR (avec validation modulo 97), IBAN, DATE_OF_BIRTH, LICENSE_PLATE.

Les types à format libre (PERSON, LOCATION, ORG, ADDRESS_FULL) sont délégués
au LLMDetector, qui sait les contextualiser.
"""

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass

from anonymia.service.entities.pii import PIISpan, PIIType

# ── Patterns compilés ───────────────────────────────────────────────────────

# Le lookbehind négatif impose que le match commence au début d'un « mot »
# d'adresse : sans lui, le moteur retente la partie locale à chaque position
# d'une longue séquence sans « @ » (coût quadratique — ReDoS mesuré à 12 s
# pour 100 000 caractères). Avec lui, une seule tentative par séquence.
_PATTERN_EMAIL = re.compile(
    r"(?<![a-zA-Z0-9._%+\-])[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}"
)

_PATTERN_PHONE = re.compile(
    r"""
    (?<!\d)                     # pas de chiffre avant (évite les faux positifs)
    (?:
        (?:\+33|0033)           # préfixe international France
        [\s.]?
        [1-9]                   # 1er chiffre (le 0 est porté par le préfixe)
    |
        0[1-9]                  # format national (0X…)
    )
    (?:[\s.\-]?\d{2}){4}       # 4 groupes de 2 chiffres
    (?!\d)                      # pas de chiffre après
    """,
    re.VERBOSE,
)

_PATTERN_NIR = re.compile(
    r"""
    (?<!\d)
    [12]                        # sexe (1 = homme, 2 = femme)
    \s?
    \d{2}                       # année de naissance (2 chiffres)
    \s?
    (?:0[1-9]|1[0-2])          # mois de naissance (01-12)
    \s?
    (?:2[AaBb]|\d{2})          # département : 01-99, 2A/2B (Corse)
    \s?
    \d{3}                       # code commune (3 chiffres)
    \s?
    \d{3}                       # numéro d'ordre dans le registre
    \s?
    \d{2}                       # clé de contrôle
    (?!\d)
    """,
    re.VERBOSE,
)

_MOIS_FR = (
    r"janvier|février|mars|avril|mai|juin"
    r"|juillet|août|septembre|octobre|novembre|décembre"
)
# « né(e) le » sert de déclencheur contextuel mais n'appartient pas à la PII :
# seul le groupe nommé `pii` (la date) forme le span, conformément à la
# convention du corpus de référence (corpus/README.md). Un lookbehind ne
# conviendrait pas : `re` exige une largeur fixe, or « né »/« née » et les
# espaces sont variables.
_PATTERN_DATE_OF_BIRTH = re.compile(
    rf"née?\s+le\s+(?P<pii>\d{{1,2}}(?:er)?\s+(?:{_MOIS_FR})\s+\d{{4}})",
    re.IGNORECASE,
)

_PATTERN_IBAN_FR = re.compile(
    r"""
    \bFR\d{2}                   # code pays + 2 chiffres de contrôle IBAN
    (?:[\s]?\d{4}){5}           # 5 groupes de 4 chiffres (RIB tronqué)
    [\s]?\d{3}\b                # 3 chiffres finaux
    """,
    re.VERBOSE,
)

_PATTERN_LICENSE_PLATE = re.compile(
    # Format SIV (post-2009) : AA-000-AA.
    # En pratique I, O et certaines paires (SS, WW) sont exclus, mais cette
    # simplification est suffisante pour la détection — les faux positifs sont
    # filtrés en aval si nécessaire.
    r"\b[A-Z]{2}-\d{3}-[A-Z]{2}\b"
)


# ── Validation algorithmique du NIR ─────────────────────────────────────────


def _validate_nir(raw: str) -> bool:
    """Valide la clé de contrôle d'un NIR selon la méthode INSEE (modulo 97).

    Gère la substitution pour les départements corses : 2A → 19, 2B → 18.
    Sans cette substitution, le modulo serait incorrect pour les Corses.

    La clé attendue est : 97 - (N mod 97), où N est le nombre de 13 chiffres.
    Si N mod 97 == 0, la clé est 97 (cas limite).
    """
    normalized = raw.replace(" ", "").upper()
    # Substitution Corse — doit précéder isdigit()
    normalized = normalized.replace("2A", "19").replace("2B", "18")

    if len(normalized) != 15 or not normalized.isdigit():
        return False

    number = int(normalized[:13])
    key = int(normalized[13:])
    expected_key = 97 - (number % 97)
    return key == expected_key


# ── Règle de détection ───────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class _Rule:
    pii_type: PIIType
    # Si le pattern définit un groupe nommé `pii`, seul ce groupe forme le
    # span ; le reste du match n'est que du contexte (ex. « né le »).
    pattern: re.Pattern
    # Validateur optionnel : si fourni, les matches échouant à la validation
    # sont silencieusement ignorés (pas de faux positif).
    validator: Callable[[str], bool] | None = None


_RULES: list[_Rule] = [
    _Rule(PIIType.EMAIL, _PATTERN_EMAIL),
    _Rule(PIIType.PHONE, _PATTERN_PHONE),
    _Rule(PIIType.NIR, _PATTERN_NIR, _validate_nir),
    _Rule(PIIType.IBAN, _PATTERN_IBAN_FR),
    _Rule(PIIType.DATE_OF_BIRTH, _PATTERN_DATE_OF_BIRTH),
    _Rule(PIIType.LICENSE_PLATE, _PATTERN_LICENSE_PLATE),
]


# ── Détecteur ────────────────────────────────────────────────────────────────

DETECTOR_NAME: str = "regex"


class RegexDetector:
    """Détecte les PII à format fixe par expressions régulières.

    Confidence toujours 1.0 : quand le pattern match ET la validation passe,
    l'identification est certaine (pas d'ambiguïté sémantique contrairement au LLM).

    Usage :
        detector = RegexDetector()
        spans = await detector.detect("Mon email est alice@example.fr.")
    """

    def name(self) -> str:
        return DETECTOR_NAME

    async def detect(self, content: str) -> list[PIISpan]:
        """Détecte toutes les PII regex dans `content`.

        Garantie d'offset : pour chaque span retourné,
        content[span.start:span.end] == span.text.

        Le balayage est CPU-bound et synchrone : il est délégué au thread pool
        pour ne pas bloquer l'event loop sur un document volumineux.
        """
        if not content:
            return []

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._scan, content)

    def _scan(self, content: str) -> list[PIISpan]:
        spans: list[PIISpan] = []

        for rule in _RULES:
            group = "pii" if "pii" in rule.pattern.groupindex else 0
            for match in rule.pattern.finditer(content):
                raw = match.group(group)
                if rule.validator is not None and not rule.validator(raw):
                    continue
                spans.append(
                    PIISpan(
                        type=rule.pii_type,
                        start=match.start(group),
                        end=match.end(group),
                        text=raw,
                        confidence=1.0,
                        detector_name=self.name(),
                    )
                )

        # Tri par position croissante pour faciliter l'anonymisation séquentielle
        return sorted(spans, key=lambda s: s.start)
