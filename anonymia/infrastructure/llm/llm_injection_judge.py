"""Juge d'injection basé sur un LLM (FO3).

Implémente InjectionJudge via un LLMClient.
Contrairement au LLMDetector, le juge n'extrait pas de PII : il rend un
verdict binaire (adversarial / légitime) avec un niveau de confiance.

Mode dégradé : si le LLMClient lève LLMUnavailableError, le juge renvoie
un verdict par défaut (is_adversarial=False, confidence=0.0). On préfère
laisser passer un contenu potentiellement adverse que bloquer un service
valide — la transparence prime sur le blocage.

Limitation (bootstrap problem) : si le juge et le détecteur utilisent le
même modèle, un prompt adversarial sophistiqué peut tromper les deux.
L'utilisation de modèles distincts renforce la défense mais n'est pas
requise dans le contexte pédagogique actuel.
"""

import logging

from anonymia.infrastructure.llm.prompt_templates import (
    JUDGE_MAX_TOKENS,
    JUDGE_SYSTEM_PROMPT,
    build_judge_message,
)
from anonymia.service.exceptions import LLMUnavailableError
from anonymia.service.interfaces.injection_judge import JudgeVerdict
from anonymia.service.interfaces.llm_client import LLMClient

logger = logging.getLogger(__name__)

_DEFAULT_VERDICT = JudgeVerdict(
    is_adversarial=False,
    confidence=0.0,
    reason="juge LLM indisponible — verdict par défaut",
)


def _parse_verdict(raw: dict) -> JudgeVerdict:
    """Extrait un JudgeVerdict depuis le dict JSON renvoyé par le LLM."""
    is_adversarial = bool(raw.get("is_adversarial", False))
    confidence = float(raw.get("confidence", 0.0))
    reason = str(raw.get("reason", ""))
    confidence = max(0.0, min(1.0, confidence))
    return JudgeVerdict(
        is_adversarial=is_adversarial,
        confidence=confidence,
        reason=reason,
    )


class LLMInjectionJudge:
    """Juge d'injection utilisant un LLM pour la classification sémantique."""

    def __init__(self, client: LLMClient) -> None:
        self._client = client

    async def judge(self, content: str) -> JudgeVerdict:
        """Renvoie un verdict sur le caractère adversarial de `content`.

        Ne lève jamais d'exception : en mode dégradé, renvoie _DEFAULT_VERDICT.
        """
        try:
            raw = await self._client.complete(
                JUDGE_SYSTEM_PROMPT,
                build_judge_message(content),
                max_tokens=JUDGE_MAX_TOKENS,
                purpose="judge",
            )
        except LLMUnavailableError:
            logger.warning("llm_judge_unavailable: verdict par défaut appliqué")
            return _DEFAULT_VERDICT
        except Exception as exc:
            logger.warning("llm_judge_error: %s — verdict par défaut appliqué", exc)
            return _DEFAULT_VERDICT

        try:
            return _parse_verdict(raw)
        except (TypeError, ValueError) as exc:
            logger.warning("llm_judge_parse_error: %s — verdict par défaut appliqué", exc)
            return _DEFAULT_VERDICT
