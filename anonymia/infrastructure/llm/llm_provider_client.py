"""Client LLM générique pour tout fournisseur exposant une API OpenAI-compatible.

Implémente l'interface LLMClient du domaine. Le nom du modèle est entièrement
configuré par l'environment (Settings.llm_model) — aucun modèle n'est
codé en dur ici, ce qui permet de changer de modèle sans toucher au code.

Garde-fous de coût et de disponibilité :
- `timeout_seconds` et `max_retries` bornent le temps pendant lequel un worker
  reste immobilisé par un appel (les défauts du SDK sont 600 s et 2 retries) ;
- `max_tokens` borne la génération ; l'appelant propose une valeur adaptée à
  sa tâche, plafonnée par `max_output_tokens` ;
- chaque appel journalise la consommation de tokens (`llm_usage`) avec la
  finalité de l'appel. L'utilisateur à l'origine de la requête est ajouté par
  le formateur de logs (voir anonymia.observability).
"""

import json
import logging
import time

from openai import AsyncOpenAI, OpenAIError

from anonymia.service.exceptions import LLMUnavailableError

logger = logging.getLogger(__name__)
usage_logger = logging.getLogger("anonymia.llm_usage")


class LLMProviderClient:
    """Wrapper async autour du SDK openai pour tout fournisseur LLM OpenAI-compatible."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        timeout_seconds: float = 30.0,
        max_retries: int = 1,
        max_output_tokens: int = 4096,
    ) -> None:
        self._client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=max_retries,
        )
        self._model = model
        self._max_output_tokens = max_output_tokens
        # Compteurs cumulés du processus (observabilité, pas de persistance).
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0
        self.total_calls: int = 0

    async def complete(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int | None = None,
        purpose: str = "generic",
    ) -> dict:
        """Envoie une requête de complétion JSON et retourne le dict parsé.

        Raises:
            LLMUnavailableError: timeout, erreur réseau, ou réponse non-JSON.
        """
        effective_max_tokens = (
            min(max_tokens, self._max_output_tokens)
            if max_tokens is not None
            else self._max_output_tokens
        )
        started = time.perf_counter()
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=0.1,
                max_tokens=effective_max_tokens,
                response_format={"type": "json_object"},
            )
        except OpenAIError as exc:
            logger.warning(
                "llm_request_failed",
                extra={"purpose": purpose, "error_type": type(exc).__name__},
            )
            raise LLMUnavailableError(f"Appel LLM échoué : {type(exc).__name__}") from exc

        self._log_usage(response, purpose, started)

        raw_content = response.choices[0].message.content or "{}"
        try:
            return json.loads(raw_content)
        except json.JSONDecodeError as exc:
            # Pas d'extrait de la réponse : elle peut contenir des PII du document.
            logger.warning(
                "llm_response_not_json",
                extra={"purpose": purpose, "output_chars": len(raw_content)},
            )
            raise LLMUnavailableError("La réponse LLM n'est pas du JSON valide.") from exc

    def _log_usage(self, response: object, purpose: str, started: float) -> None:
        usage = getattr(response, "usage", None)
        prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
        completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
        self.total_calls += 1
        self.total_prompt_tokens += prompt_tokens
        self.total_completion_tokens += completion_tokens
        usage_logger.info(
            "llm_usage",
            extra={
                "purpose": purpose,
                "model": self._model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
                "latency_ms": round((time.perf_counter() - started) * 1000),
                "cumulative_prompt_tokens": self.total_prompt_tokens,
                "cumulative_completion_tokens": self.total_completion_tokens,
                "cumulative_calls": self.total_calls,
            },
        )
