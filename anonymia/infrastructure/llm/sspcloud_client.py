"""Client LLM pour l'API OpenAI-compatible de SSPCloud (ou Ollama local).

Implémente l'interface LLMClient du domaine. Le nom du modèle est entièrement
configuré par l'environment (Settings.llm_model) — aucun modèle n'est
codé en dur ici, ce qui permet de changer de modèle sans toucher au code.
"""

import json
import logging

from openai import AsyncOpenAI, OpenAIError

from anonymia.service.exceptions import LLMUnavailableError

logger = logging.getLogger(__name__)


class SSPCloudClient:
    """Wrapper async autour du SDK openai pour l'API SSPCloud / Ollama."""

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key)
        self._model = model

    async def complete(self, system: str, user: str, schema: dict) -> dict:
        """Envoie une requête de complétion JSON et retourne le dict parsé.

        Le paramètre `schema` est accepté pour compatibilité avec l'interface
        LLMClient mais non transmis à l'API : on utilise `json_object` mode,
        plus largement supporté que le mode `json_schema` strict.

        Raises:
            LLMUnavailableError: timeout, erreur réseau, ou réponse non-JSON.
        """
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0.1,
                response_format={"type": "json_object"},
            )
        except OpenAIError as exc:
            logger.warning("llm_request_failed", extra={"error": str(exc)})
            raise LLMUnavailableError(f"Appel LLM échoué : {exc}") from exc

        raw_content = response.choices[0].message.content or "{}"
        try:
            return json.loads(raw_content)
        except json.JSONDecodeError as exc:
            logger.warning(
                "llm_response_not_json",
                extra={"preview": raw_content[:200]},
            )
            raise LLMUnavailableError("La réponse LLM n'est pas du JSON valide.") from exc
