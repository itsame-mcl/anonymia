"""Entité du domaine représentant une entrée de journal d'audit."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditEntry:
    """Métadonnées d'un traitement d'anonymisation.

    Le contenu brut du document n'est jamais stocké — seul `source_hash`
    (SHA-256) permet d'identifier un document sans le révéler.
    `username` est populé via JOIN lors de la lecture, absent à l'écriture.
    """

    id: UUID
    user_id: UUID
    timestamp: datetime
    source_hash: str
    pii_summary: dict[str, int]
    detectors_used: list[str]
    injection_attempt: bool
    strategy: str
    username: str | None = field(default=None)
