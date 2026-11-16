"""Résultat agrégé d'une détection multi-détecteurs."""

from dataclasses import dataclass

from anonymia.service.entities.injection import JudgeVerdict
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

    `injection_threats` et `judge_verdict` détaillent ce signalement (patterns
    du filtre statique, verdict du juge LLM) pour la trace superviseur.
    """

    spans: tuple[PIISpan, ...] = ()
    raw_spans: tuple[PIISpan, ...] = ()
    injection_detected: bool = False
    injection_threats: tuple[str, ...] = ()
    judge_verdict: JudgeVerdict | None = None
