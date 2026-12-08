"""Vérification de la sortie du LLM avant intégration dans le pipeline (F5).

Le LLM retourne le texte littéral de chaque PII détectée (champ "text").
L'OutputVerifier localise ces textes dans le document source via re.finditer,
ce qui évite de demander des positions de caractères au LLM — tâche mécanique
pour laquelle les modèles sont peu fiables sur les textes accentués.

Critères de validation :
1. Le JSON est parsable et le champ "spans" est présent.
2. Chaque span a un champ "text" non vide.
3. Le texte est trouvé au moins une fois dans le document source.
4. Le texte contient au moins un caractère alphanumérique (pas que ponctuation).
5. Les occurrences chevauchant un span déjà validé sont ignorées.
"""

import logging
import re
from typing import Any

from anonymia.service.entities.pii import PIISpan, PIIType

logger = logging.getLogger(__name__)


class OutputVerifier:
    """Filtre les spans produits par le LLM selon les critères de validité."""

    def verify(
        self, raw: dict[str, Any], content: str, detector_name: str = "llm"
    ) -> list[PIISpan]:
        """Localise dans `content` les textes de PII retournés par le LLM.

        Args:
            raw: dictionnaire issu du JSON du LLM
                 (attendu : {"spans": [{"text": str, "type": str}]}).
            content: document original (sert à localiser les textes).
            detector_name: nom du détecteur, pour les métadonnées de span.

        Returns:
            Liste de PIISpan valides, triés par position, sans chevauchement.
        """
        raw_spans = raw.get("spans", [])
        if not isinstance(raw_spans, list):
            logger.warning("llm_output_invalid: 'spans' n'est pas une liste")
            return []

        candidates: list[tuple[int, int, str, PIIType, float]] = []
        rejected = 0
        seen_texts: set[tuple[str, str]] = set()

        for item in raw_spans:
            if not isinstance(item, dict):
                rejected += 1
                continue

            text_value = item.get("text", "")
            type_str = item.get("type", "")

            if not isinstance(text_value, str) or not text_value.strip():
                rejected += 1
                continue

            text_value = text_value.strip()

            # Critère 4 : au moins un caractère alphanumérique
            if not any(c.isalnum() for c in text_value):
                rejected += 1
                continue

            # Évite de chercher plusieurs fois le même texte/type
            key = (text_value, type_str)
            if key in seen_texts:
                continue
            seen_texts.add(key)

            pii_type = PIIType(type_str) if type_str in PIIType.__members__ else PIIType.UNKNOWN

            raw_conf = item.get("confidence")
            if isinstance(raw_conf, (int, float)) and not isinstance(raw_conf, bool):
                confidence = float(max(0.0, min(1.0, raw_conf)))
            else:
                confidence = 0.85

            # Critère 3 : cherche toutes les occurrences dans le document
            matches = list(re.finditer(re.escape(text_value), content))
            if not matches:
                rejected += 1
                continue

            for match in matches:
                candidates.append((match.start(), match.end(), text_value, pii_type, confidence))

        # Tri par position puis filtrage des chevauchements
        candidates.sort(key=lambda t: t[0])
        valid: list[PIISpan] = []
        for start, end, text, pii_type, confidence in candidates:
            if valid and start < valid[-1].end:
                continue  # chevauche le span précédent
            valid.append(
                PIISpan(
                    type=pii_type,
                    start=start,
                    end=end,
                    text=text,
                    confidence=confidence,
                    detector_name=detector_name,
                )
            )

        if rejected:
            logger.warning(
                "llm_output_spans_rejected",
                extra={"rejected": rejected, "total": len(raw_spans)},
            )

        return valid
