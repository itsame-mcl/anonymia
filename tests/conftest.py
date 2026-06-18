"""Fixtures partagées entre les suites de tests d'intégration LLM."""

import pytest

from anonymia.infrastructure.detectors.llm_detector import LLMDetector
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.output_verifier import OutputVerifier


@pytest.fixture
def real_llm_detector() -> LLMDetector:
    """LLMDetector câblé sur le vrai SSPCloudClient configuré dans .env.

    Nécessite LLM_ENABLED=true et une clé API valide dans .env.
    Tous les tests qui utilisent cette fixture doivent être marqués
    @pytest.mark.integration pour être exclus par défaut.
    """
    from anonymia.infrastructure.llm.sspcloud_client import SSPCloudClient
    from anonymia.settings import get_settings

    settings = get_settings()
    client = SSPCloudClient(
        base_url=settings.llm_base_url,
        api_key=settings.sspcloud_api_key.get_secret_value(),
        model=settings.llm_model,
    )
    return LLMDetector(
        client=client,
        injection_filter=InjectionFilter(),
        output_verifier=OutputVerifier(),
    )
