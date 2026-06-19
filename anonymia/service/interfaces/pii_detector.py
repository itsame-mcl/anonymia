"""Interface du détecteur de PII.

Toute implémentation concrète (RegexDetector, LLMDetector, SpacyDetector)
doit satisfaire ce Protocol. L'injection de dépendances FastAPI s'appuie
sur ce type pour injecter le bon détecteur au moment du démarrage.
"""

from typing import Protocol, runtime_checkable

from anonymia.service.entities.pii import PIISpan
from anonymia.service.interfaces.injection_judge import JudgeVerdict


@runtime_checkable
class PIIDetector(Protocol):
    """Détecte les données personnelles dans un texte et renvoie les spans."""

    async def detect(self, content: str) -> list[PIISpan]:
        """Analyse `content` et renvoie la liste des PII détectées.

        Chaque PIISpan vérifie : content[span.start:span.end] == span.text.
        Renvoie une liste vide si aucune PII n'est détectée.
        """
        ...

    def name(self) -> str:
        """Identifiant stable du détecteur (ex. "regex", "llm", "spacy").

        Utilisé dans les logs d'audit (F4) et les métadonnées des spans.
        """
        ...



@runtime_checkable
class InjectionAwareDetector(PIIDetector, Protocol):
    """Variante de PIIDetector qui surveille les tentatives d'injection (F5).

    Seul LLMDetector l'implémente. Utiliser isinstance() dans DetectionService
    pour n'appeler ces méthodes que sur les détecteurs qui le supportent.
    Toutes doivent être appelées APRÈS detect().
    """

    def injection_detected(self) -> bool:
        """True si la dernière détection a repéré une tentative d'injection."""
        ...

    def injection_threats(self) -> list[str]:
        """Noms des patterns d'injection détectés par l'InjectionFilter."""
        ...

    def judge_verdict(self) -> JudgeVerdict | None:
        """Verdict du juge LLM, ou None si le juge n'est pas configuré."""
        ...
