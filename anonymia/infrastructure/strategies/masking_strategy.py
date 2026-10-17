import hashlib

from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.entities.pii import PIISpan, PIIType


class MaskingStrategy:
    """Remplace chaque PII par un label positionnel : [TYPE_N].

    Exemples : [EMAIL_1], [EMAIL_2], [PHONE_1]. Le compteur est par type et
    repart de 1 à chaque document — deux emails dans le même document donnent
    [EMAIL_1] et [EMAIL_2], pas [EMAIL_1] et [EMAIL_1].
    """

    def name(self) -> str:
        return "masking"

    async def apply(
        self,
        content: str,
        spans: list[PIISpan],
        *,
        injection_suspected: bool = False,
    ) -> AnonymizedDocument:
        """Anonymise `content` en remplaçant les spans par leurs labels.

        Les spans doivent être triés par ordre croissant de `start`.
        Le remplacement s'effectue de droite à gauche pour préserver les
        offsets sans recalcul.
        """
        source_id = hashlib.sha256(content.encode()).hexdigest()

        # UNKNOWN : détecté (visible dans la trace) mais non anonymisé par convention
        effective_spans = [s for s in spans if s.type != PIIType.UNKNOWN]

        if not effective_spans:
            return AnonymizedDocument(
                source_id=source_id,
                content=content,
                strategy=self.name(),
            )

        # Assigne un label ordinal à chaque span (gauche → droite)
        type_counters: dict[PIIType, int] = {}
        labels: list[str] = []
        for span in effective_spans:
            n = type_counters.get(span.type, 0) + 1
            type_counters[span.type] = n
            labels.append(f"[{span.type}_{n}]")

        # Remplace de droite à gauche pour ne pas décaler les offsets amont
        result = content
        for span, label in zip(reversed(effective_spans), reversed(labels), strict=True):
            result = result[: span.start] + label + result[span.end :]

        return AnonymizedDocument(
            source_id=source_id,
            content=result,
            strategy=self.name(),
            pii_count=dict(type_counters),
        )
