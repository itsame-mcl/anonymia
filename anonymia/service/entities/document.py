"""Entités du domaine liées aux documents anonymisés."""

from dataclasses import dataclass, field

from anonymia.service.entities.detection_result import DetectionResult
from anonymia.service.entities.pii import PIIType


@dataclass(frozen=True, slots=True, kw_only=True)
class AnonymizedDocument:
    """Résultat de l'anonymisation d'un document source.

    `source_id` est le hash SHA-256 du document d'origine (jamais stocké en BDD
    en clair, cf. F4). `pii_count` résume les PII remplacées par type.

    `used_fallback` est True si LLMAnonymizationStrategy a dû basculer sur le
    masquage (LLM indisponible, suspicion d'injection, vérification échouée).
    `leaks` liste les *types* (jamais le texte) des PII oracle réapparues dans
    la sortie LLM — non vide uniquement quand la vérification a échoué.
    `injection_detected` reporte le verdict de la détection (filtre statique
    ou juge LLM) pour que la couche présentation puisse en tirer les
    conséquences (pénalité de débit) sans relancer l'analyse.
    """

    source_id: str
    content: str
    strategy: str
    pii_count: dict[PIIType, int] = field(default_factory=dict)
    used_fallback: bool = False
    leaks: list[str] = field(default_factory=list)
    injection_detected: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class AnonymizationTrace:
    """Document anonymisé accompagné du résultat de détection qui l'a produit.

    Renvoyé par `AnonymizationService.trace` pour l'inspection superviseur :
    spans avant et après fusion, menaces d'injection, verdict du juge.
    """

    detection: DetectionResult
    document: AnonymizedDocument
