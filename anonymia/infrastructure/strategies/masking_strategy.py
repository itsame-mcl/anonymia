import hashlib
from collections import Counter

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

        Les spans doivent être triés par `start` croissant et ne pas se
        chevaucher (c'est ce que fournit DetectionService) ; un span qui
        chevauche le précédent est ignoré. Le texte est reconstruit de gauche
        à droite : ce qui sépare deux spans est recopié tel quel, chaque span
        est remplacé par son label.
        """
        counters: Counter[PIIType] = Counter()
        parts: list[str] = []
        cursor = 0
        for span in spans:
            # UNKNOWN : détecté (visible dans la trace) mais non anonymisé par convention
            if span.type == PIIType.UNKNOWN:
                continue
            # Chevauchement (précondition non respectée) : le span est ignoré.
            # Le traiter ferait reculer le curseur et recopier en clair une
            # partie de la PII précédente.
            if span.start < cursor:
                continue
            counters[span.type] += 1
            parts.append(content[cursor : span.start])
            parts.append(f"[{span.type}_{counters[span.type]}]")
            cursor = span.end
        parts.append(content[cursor:])

        return AnonymizedDocument(
            source_id=hashlib.sha256(content.encode()).hexdigest(),
            content="".join(parts),
            strategy=self.name(),
            pii_count=dict(counters),
        )
