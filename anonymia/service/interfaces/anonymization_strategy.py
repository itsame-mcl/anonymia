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

    async def apply(
        self,
        content: str,
        spans: list[PIISpan],
        *,
        injection_suspected: bool = False,
    ) -> AnonymizedDocument:
        """Produit un document anonymisé à partir du contenu source et des spans détectés.

        Les spans doivent être triés par ordre croissant de `start` et ne pas
        se chevaucher (DetectionService les fusionne en amont). Par défense en
        profondeur, les implémentations ignorent un span qui chevauche le
        précédent plutôt que de recopier en clair une partie de PII.

        `injection_suspected` signale qu'une tentative de manipulation a été
        repérée pendant la détection (filtre statique ou juge LLM). Les
        stratégies déterministes l'ignorent ; une stratégie qui délègue la
        réécriture à un LLM doit refuser de le faire et basculer sur un
        traitement déterministe.
        """
        ...

    def name(self) -> str:
        """Identifiant stable de la stratégie (ex. "masking", "pseudonymization")."""
        ...
