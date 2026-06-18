"""Fixtures partagées entre les suites de tests d'intégration LLM."""

import pytest

from anonymia.infrastructure.detectors.llm_detector import LLMDetector
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.llm_injection_judge import LLMInjectionJudge
from anonymia.infrastructure.llm.output_verifier import OutputVerifier


def _make_sspcloud_client():  # type: ignore[no-untyped-def]
    from anonymia.infrastructure.llm.sspcloud_client import SSPCloudClient
    from anonymia.settings import get_settings

    settings = get_settings()
    return SSPCloudClient(
        base_url=settings.llm_base_url,
        api_key=settings.sspcloud_api_key.get_secret_value(),
        model=settings.llm_model,
    )


@pytest.fixture
def real_llm_detector() -> LLMDetector:
    """LLMDetector sans juge — câblé sur le vrai SSPCloudClient.

    Nécessite LLM_ENABLED=true et une clé API valide dans .env.
    Tous les tests qui utilisent cette fixture doivent être marqués
    @pytest.mark.integration pour être exclus par défaut.
    """
    return LLMDetector(
        client=_make_sspcloud_client(),
        injection_filter=InjectionFilter(),
        output_verifier=OutputVerifier(),
    )


@pytest.fixture
def real_llm_detector_with_judge() -> LLMDetector:
    """LLMDetector avec LLMInjectionJudge activé — même client partagé (FO6).

    Le juge et le détecteur partagent le même SSPCloudClient : les deux appels
    LLM partent en parallèle via asyncio.gather dans LLMDetector.detect().
    """
    client = _make_sspcloud_client()
    return LLMDetector(
        client=client,
        injection_filter=InjectionFilter(),
        output_verifier=OutputVerifier(),
        judge=LLMInjectionJudge(client=client),
    )
