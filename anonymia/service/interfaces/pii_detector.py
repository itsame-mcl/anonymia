"""Interface du détecteur de PII.

Toute implémentation concrète (RegexDetector, LLMDetector, SpacyDetector)
doit satisfaire ce Protocol. L'injection de dépendances FastAPI s'appuie
sur ce type pour injecter le bon détecteur au moment du démarrage.
"""

from typing import Protocol, runtime_checkable

from anonymia.service.entities.injection import InjectionReport
from anonymia.service.entities.pii import PIISpan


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
    """Détecteur qui surveille aussi les tentatives d'injection (F5).

    Seul LLMDetector l'implémente. DetectionService appelle `detect_with_report`
    sur ces détecteurs (reconnus par isinstance) pour récupérer, en plus des
    spans, ce qui a été observé sur le contenu soumis.
    """

    async def detect_with_report(self, content: str) -> tuple[list[PIISpan], InjectionReport]:
        """Comme `detect`, accompagné du rapport d'injection de cette détection."""
        ...
