"""Entités du domaine liées aux documents anonymisés."""

from dataclasses import dataclass, field

from anonymia.service.entities.pii import PIIType


@dataclass(frozen=True, slots=True, kw_only=True)
class AnonymizedDocument:
    """Résultat de l'anonymisation d'un document source.

    `source_id` est l'UUID du document d'origine (non stocké en BDD — seul son
    hash SHA-256 l'est, cf. F4). `pii_count` résume les PII remplacées par type.
    """

    source_id: str
    content: str
    strategy: str
    pii_count: dict[PIIType, int] = field(default_factory=dict)
