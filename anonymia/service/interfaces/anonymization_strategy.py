"""Interface de la stratégie d'anonymisation.

Deux implémentations prévues en base :
  - MaskingStrategy     : remplace par [TYPE_N] (ex. [NOM_1])
  - PseudonymizationStrategy : substitution cohérente (même valeur → même pseudonyme)
"""

from typing import Protocol, runtime_checkable

from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.entities.pii import PIISpan


@runtime_checkable
class AnonymizationStrategy(Protocol):
    """Applique une stratégie d'anonymisation à un document."""

    async def apply(self, content: str, spans: list[PIISpan]) -> AnonymizedDocument:
        """Produit un document anonymisé à partir du contenu source et des spans détectés.

        Les spans doivent être triés par ordre croissant de `start`. Les
        implémentations gérent les chevauchements éventuels (priorité au span
        le plus long ou le plus confiant — à décider par implémentation).
        """
        ...

    def name(self) -> str:
        """Identifiant stable de la stratégie (ex. "masking", "pseudonymization")."""
        ...
