"""Vérification de la sortie du LLM avant intégration dans le pipeline (F5).

Quatre critères de validation (guide pédagogique, annexe F) :
1. Le JSON est parsable et le champ "spans" est présent.
2. Pour chaque span : 0 <= start < end <= len(document).
3. document[start:end] est non vide et pas uniquement de la ponctuation.
4. Pas de chevauchement contradictoire entre les spans du LLM.

Tout span invalide est rejeté silencieusement. Le nombre de rejets est
logué — une proportion élevée de rejets peut indiquer un détournement du
modèle ou un problème de format de réponse.
"""

import logging
import string

from anonymia.service.entities.pii import PIISpan, PIIType

logger = logging.getLogger(__name__)

_PUNCTUATION = set(string.punctuation + " \t\n\r")


def _is_valid_type(type_str: str) -> bool:
    try:
        PIIType(type_str)
        return True
    except ValueError:
        return False


def _is_meaningful_text(text: str) -> bool:
    """Vérifie que le texte n'est pas uniquement de la ponctuation/espaces."""
    return any(c not in _PUNCTUATION for c in text)


class OutputVerifier:
    """Filtre les spans produits par le LLM selon les 4 critères de validité."""

    def verify(self, raw: dict, content: str, detector_name: str = "llm") -> list[PIISpan]:
        """Retourne les spans valides extraits de `raw`.

        Args:
            raw: dictionnaire issu du JSON renvoyé par le LLM
                 (attendu : {"spans": [{"start": int, "end": int, "type": str}]}).
            content: document original (sert à valider les offsets).
            detector_name: nom du détecteur, pour les métadonnées de span.

        Returns:
            Liste de PIISpan valides, sans chevauchement.
        """
        doc_len = len(content)
        raw_spans = raw.get("spans", [])
        if not isinstance(raw_spans, list):
            logger.warning("llm_output_invalid: 'spans' n'est pas une liste")
            return []

        valid: list[PIISpan] = []
        rejected = 0

        for item in raw_spans:
            # Critère 1 : structure minimale présente
            if not isinstance(item, dict):
                rejected += 1
                continue
            start = item.get("start")
            end = item.get("end")
            type_str = item.get("type", "")

            if not (isinstance(start, int) and isinstance(end, int)):
                rejected += 1
                continue

            # Critère 2 : offsets valides
            if not (0 <= start < end <= doc_len):
                rejected += 1
                continue

            # Critère 3 : texte non vide et non uniquement ponctuation
            text = content[start:end]
            if not _is_meaningful_text(text):
                rejected += 1
                continue

            # Type PII reconnu (UNKNOWN autorisé comme fallback)
            pii_type = PIIType(type_str) if _is_valid_type(type_str) else PIIType.UNKNOWN

            # Critère 4 : pas de chevauchement avec le span précédent
            if valid and start < valid[-1].end:
                rejected += 1
                continue

            valid.append(
                PIISpan(
                    type=pii_type,
                    start=start,
                    end=end,
                    text=text,
                    confidence=0.85,
                    detector_name=detector_name,
                )
            )

        if rejected:
            logger.warning(
                "llm_output_spans_rejected",
                extra={"rejected": rejected, "total": len(raw_spans)},
            )

        return valid
