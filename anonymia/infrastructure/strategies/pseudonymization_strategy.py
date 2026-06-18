import hashlib

from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.entities.pii import PIISpan, PIIType

_PERSON_PSEUDONYMS = [
    "Jean Martin",
    "Marie Dubois",
    "Paul Bernard",
    "Sophie Lefebvre",
    "Pierre Thomas",
    "Claire Moreau",
    "Louis Roux",
    "Camille Simon",
    "Antoine Leroy",
    "Julie Laurent",
    "François Girard",
    "Emma Marchand",
    "Hugo Fontaine",
    "Alice Perrin",
    "Étienne Lambert",
    "Inès Rousseau",
]


class PseudonymizationStrategy:
    """Substitution cohérente : même valeur source → même pseudonyme dans le document.

    PERSON → prénom + nom fictifs français (cycliques si > 16 personnes distinctes).
    Autres types → labels positionnels [TYPE_N] stables (même texte = même label).
    """

    def name(self) -> str:
        return "pseudonymization"

    def apply(self, content: str, spans: list[PIISpan]) -> AnonymizedDocument:
        source_id = hashlib.sha256(content.encode()).hexdigest()

        # UNKNOWN : détecté (visible dans la trace) mais non anonymisé par convention
        effective_spans = [s for s in spans if s.type != PIIType.UNKNOWN]

        if not effective_spans:
            return AnonymizedDocument(
                source_id=source_id,
                content=content,
                strategy=self.name(),
            )

        mapping: dict[str, str] = {}
        unique_counters: dict[PIIType, int] = {}

        def _get_pseudonym(text: str, pii_type: PIIType) -> str:
            if text in mapping:
                return mapping[text]
            n = unique_counters.get(pii_type, 0) + 1
            unique_counters[pii_type] = n
            if pii_type == PIIType.PERSON:
                pseudonym = _PERSON_PSEUDONYMS[(n - 1) % len(_PERSON_PSEUDONYMS)]
            else:
                pseudonym = f"[{pii_type}_{n}]"
            mapping[text] = pseudonym
            return pseudonym

        # Passe 1 : assigner les pseudonymes de gauche à droite (compteurs ordonnés)
        labels = [_get_pseudonym(s.text, s.type) for s in effective_spans]

        # Passe 2 : substituer de droite à gauche pour ne pas décaler les offsets
        result = content
        for span, label in zip(reversed(effective_spans), reversed(labels), strict=True):
            result = result[: span.start] + label + result[span.end :]

        # pii_count : occurrences totales par type (cohérent avec MaskingStrategy)
        pii_count: dict[PIIType, int] = {}
        for span in effective_spans:
            pii_count[span.type] = pii_count.get(span.type, 0) + 1

        return AnonymizedDocument(
            source_id=source_id,
            content=result,
            strategy=self.name(),
            pii_count=pii_count,
        )
