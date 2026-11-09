"""Résultat agrégé d'une détection multi-détecteurs."""

from dataclasses import dataclass, field

from anonymia.service.entities.pii import PIISpan


@dataclass(frozen=True, slots=True, kw_only=True)
class DetectionResult:
    """Spans détectés + métadonnées de la passe de détection.

    `spans` : spans après résolution des chevauchements (un seul span par zone,
    le plus confiant gagne). C'est cette liste qui sert à l'anonymisation.

    `raw_spans` : tous les spans de tous les détecteurs avant résolution,
    triés par position. Utile pour la trace pédagogique : permet de voir
    quels détecteurs ont « voté » pour une même entité.

    `injection_detected` est True si au moins un détecteur a signalé une
    tentative d'injection dans le contenu soumis. Cette information remonte
    vers l'AuditEntry (F4/F5).
    """

    spans: tuple[PIISpan, ...] = field(default_factory=tuple)
    raw_spans: tuple[PIISpan, ...] = field(default_factory=tuple)
    injection_detected: bool = False
