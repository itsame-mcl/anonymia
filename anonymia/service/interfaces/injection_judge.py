"""Interface du juge d'injection LLM (FO3).

Séparé de PIIDetector : le juge n'est pas un détecteur de PII, il évalue
la nature du contenu soumis. Peut être utilisé en parallèle du LLMDetector.
"""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True, kw_only=True)
class JudgeVerdict:
    """Verdict du juge sur la nature adversariale d'un contenu."""

    is_adversarial: bool
    confidence: float  # 0.0 (incertain) à 1.0 (certain)
    reason: str  # explication courte en français


class InjectionJudge(Protocol):
    """Évalue si un contenu est une tentative d'injection de prompt."""

    async def judge(self, content: str) -> JudgeVerdict:
        """Analyse `content` et renvoie un verdict sur son caractère adversarial.

        Ne lève jamais d'exception : en cas d'indisponibilité du service sous-jacent,
        renvoie un JudgeVerdict par défaut (is_adversarial=False).
        """
        ...
