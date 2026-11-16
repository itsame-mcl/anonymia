"""Entités du domaine liées à la détection d'injection de prompt (F5, FO3)."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class JudgeVerdict:
    """Verdict du juge LLM (FO3) sur la nature adversariale d'un contenu."""

    is_adversarial: bool
    confidence: float  # 0.0 (incertain) à 1.0 (certain)
    reason: str  # explication courte en français


@dataclass(frozen=True, slots=True, kw_only=True)
class InjectionReport:
    """Ce qu'un détecteur a observé en matière d'injection pendant une détection.

    `threats` : noms des patterns repérés par l'InjectionFilter (F5).
    `judge_verdict` : verdict du juge LLM (FO3), None si aucun juge n'est configuré.
    `detected` : conclusion — True si le filtre a trouvé au moins un pattern ou
    si le juge a rendu un verdict adversarial au-dessus du seuil de confiance.
    """

    threats: tuple[str, ...] = ()
    judge_verdict: JudgeVerdict | None = None
    detected: bool = False
