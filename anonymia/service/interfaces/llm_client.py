"""Interface du client LLM.

Abstraction sur le transport HTTP vers le LLM (fournisseur OpenAI-compatible
distant ou Ollama local).
Le `LLMDetector` n'importe jamais `openai` directement — il dépend de ce
Protocol, ce qui permet de le tester avec un AsyncMock sans réseau.
"""

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class LLMClient(Protocol):
    """Envoie une requête de complétion à un LLM et renvoie la réponse parsée."""

    async def complete(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int | None = None,
        purpose: str = "generic",
    ) -> dict[str, Any]:
        """Complète un échange (system + user) et renvoie un dict JSON parsé.

        Args:
            system: contenu du message système (prompt de cadrage).
            user: contenu du message utilisateur (document à analyser).
            max_tokens: borne de génération proposée par l'appelant (l'implémentation
                peut la plafonner). None = plafond de l'implémentation.
            purpose: finalité de l'appel ("detect", "judge", "anonymize"…),
                utilisée pour la journalisation de la consommation.

        Returns:
            Dictionnaire Python issu du JSON renvoyé par le modèle.

        Raises:
            LLMUnavailableError: si le service LLM est injoignable ou renvoie
                une erreur HTTP non récupérable.
        """
        ...
