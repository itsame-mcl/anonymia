"""Interface du client LLM.

Abstraction sur le transport HTTP vers le LLM (SSPCloud ou Ollama local).
Le `LLMDetector` n'importe jamais `openai` directement — il dépend de ce
Protocol, ce qui permet de le tester avec un AsyncMock sans réseau.
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMClient(Protocol):
    """Envoie une requête de complétion à un LLM et renvoie la réponse parsée."""

    async def complete(
        self,
        system: str,
        user: str,
        schema: dict,
    ) -> dict:
        """Complète un échange (system + user) et renvoie un dict JSON parsé.

        Args:
            system: contenu du message système (prompt de cadrage).
            user: contenu du message utilisateur (document à analyser).
            schema: JSON Schema décrivant le format de sortie attendu.
                    Transmis au LLM via `response_format` si supporté.

        Returns:
            Dictionnaire Python issu du JSON renvoyé par le modèle.

        Raises:
            LLMUnavailableError: si le service LLM est injoignable ou renvoie
                une erreur HTTP non récupérable.
        """
        ...
