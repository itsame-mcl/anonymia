"""Entités du domaine liées aux documents anonymisés."""

from dataclasses import dataclass, field

from anonymia.service.entities.pii import PIIType


@dataclass(frozen=True, slots=True, kw_only=True)
class AnonymizedDocument:
    """Résultat de l'anonymisation d'un document source.

    `source_id` est le hash SHA-256 du document d'origine (jamais stocké en BDD
    en clair, cf. F4). `pii_count` résume les PII remplacées par type.

    `used_fallback` est True si LLMAnonymizationStrategy a dû basculer sur le
    masquage faute de LLM disponible ou suite à un échec de vérification oracle.
    `leaks` liste les PII oracle qui sont réapparues dans la sortie LLM (non vide
    uniquement quand la vérification a échoué et déclenché le fallback).
    """

    source_id: str
    content: str
    strategy: str
    pii_count: dict[PIIType, int] = field(default_factory=dict)
    used_fallback: bool = False
    leaks: list[str] = field(default_factory=list)
