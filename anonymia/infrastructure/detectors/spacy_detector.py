"""Détecteur de PII basé sur spaCy NER (FO1).

Utilise fr_core_news_lg pour reconnaître les entités nommées dans un texte
français : personnes (PER), lieux (LOC), organisations (ORG) et entités
diverses (MISC). Le modèle est chargé une seule fois au démarrage de
l'application (via app.state.spacy_model) et injecté au constructeur.

Différence avec RegexDetector et LLMDetector :
- Pas de dépendance réseau : le modèle est local.
- Déterministe : même entrée → même sortie (contrairement au LLM).
- Limité aux entités nommées classiques : ne détecte pas NIR, IBAN, emails...
  Ces types restent la responsabilité du RegexDetector.

Confiance fixe (SPACY_DEFAULT_CONFIDENCE) : spaCy NER ne fournit pas de
score de confiance par entité dans la sortie standard de fr_core_news_lg.
La valeur par défaut (0.80) reflète le positionnement du détecteur : plus
robuste sur les noms propres que le LLM sur des textes courts, mais moins
précis sur les noms étrangers ou les entités ambiguës.

Async : spaCy est synchrone et CPU-bound. run_in_executor délègue l'appel
au thread pool par défaut pour ne pas bloquer l'event loop.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from anonymia.service.entities.pii import PIISpan, PIIType

if TYPE_CHECKING:
    from spacy.language import Language

logger = logging.getLogger(__name__)

SPACY_DEFAULT_CONFIDENCE: float = 0.80
SPACY_MODEL_NAME: str = "fr_core_news_lg"

_LABEL_MAP: dict[str, PIIType] = {
    "PER": PIIType.PERSON,
    "LOC": PIIType.LOCATION,
    "ORG": PIIType.ORG,
    "MISC": PIIType.UNKNOWN,
}


def load_spacy_model(model_name: str = SPACY_MODEL_NAME) -> Language | None:
    """Charge le modèle NER, ou renvoie None (mode dégradé) s'il est indisponible.

    spaCy est importé ici, à la demande : le paquet est une dépendance
    optionnelle (extra `nlp`) et son import coûte plusieurs secondes.
    """
    try:
        import spacy

        nlp = spacy.load(model_name)
    except (ImportError, OSError) as exc:
        logger.warning(
            "spacy_unavailable",
            extra={"model": model_name, "error_type": type(exc).__name__},
        )
        return None
    logger.info("spacy_model_loaded", extra={"model": model_name})
    return nlp


class SpacyDetector:
    """Détecte les entités nommées via un modèle spaCy.

    Usage :
        import spacy
        nlp = spacy.load("fr_core_news_lg")
        detector = SpacyDetector(nlp=nlp)
        spans = await detector.detect("Pierre Dupont habite à Lyon.")
    """

    def __init__(
        self,
        nlp: Language,
        confidence: float = SPACY_DEFAULT_CONFIDENCE,
    ) -> None:
        self._nlp = nlp
        self._confidence = confidence

    def name(self) -> str:
        return "spacy"

    async def detect(self, content: str) -> list[PIISpan]:
        """Détecte les entités nommées dans `content`.

        Les types spaCy sont mappés vers PIIType selon _LABEL_MAP.
        MISC est conservé comme PIIType.UNKNOWN (visible dans la trace,
        non anonymisé par les stratégies).

        Garantie d'offset : pour chaque span, content[span.start:span.end] == span.text.
        spaCy garantit cette propriété via ent.start_char / ent.end_char.
        """
        if not content:
            return []

        loop = asyncio.get_running_loop()
        doc = await loop.run_in_executor(None, self._nlp, content)

        spans: list[PIISpan] = []
        for ent in doc.ents:
            pii_type = _LABEL_MAP.get(ent.label_)
            if pii_type is None:
                continue
            spans.append(
                PIISpan(
                    type=pii_type,
                    start=ent.start_char,
                    end=ent.end_char,
                    text=ent.text,
                    confidence=self._confidence,
                    detector_name=self.name(),
                )
            )

        return sorted(spans, key=lambda s: s.start)
