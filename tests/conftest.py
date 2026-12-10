"""Fixtures partagées entre les suites de tests d'intégration LLM."""

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

import pytest

from anonymia.infrastructure.detectors.llm_detector import LLMDetector
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.llm_injection_judge import LLMInjectionJudge
from anonymia.infrastructure.llm.output_verifier import OutputVerifier

if TYPE_CHECKING:
    from anonymia.infrastructure.llm.llm_provider_client import LLMProviderClient


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rend les tests indépendants du `.env` du développeur.

    `Settings()` lit `.env` ; un fichier local avec EXPOSE_API_DOCS=true ou
    REGISTRATION_OPEN=true ferait échouer les tests de valeurs par défaut.
    Les variables d'environnement priment sur `.env` : on fixe ici celles
    qui conditionnent le comportement testé, et on vide le cache de
    get_settings() avant et après chaque test. Les variables LLM ne sont
    pas touchées : les tests d'intégration en ont besoin telles quelles.
    """
    from anonymia.settings import get_settings

    monkeypatch.setenv("EXPOSE_API_DOCS", "false")
    monkeypatch.setenv("REGISTRATION_OPEN", "false")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _make_llm_provider_client() -> "LLMProviderClient":
    """Client réel, uniquement si le LLM est explicitement activé.

    Garde-fou : un runner qui disposerait d'une clé dans son environnement
    sans LLM_ENABLED=true ne doit jamais envoyer de prompt (ni consommer de
    quota) par simple exécution de `pytest -m integration`.
    """
    from anonymia.infrastructure.llm.llm_provider_client import LLMProviderClient
    from anonymia.settings import get_settings

    settings = get_settings()
    if not settings.llm_enabled or not settings.llm_api_key.get_secret_value():
        pytest.skip("LLM non activé (LLM_ENABLED=true et LLM_API_KEY requis)")
    return LLMProviderClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        max_output_tokens=settings.llm_max_output_tokens,
    )


@pytest.fixture
async def real_llm_provider_client() -> AsyncIterator["LLMProviderClient"]:
    """Vrai LLMProviderClient, fermé en fin de test dans la boucle du test.

    pytest-asyncio crée une boucle par test : un client non fermé serait
    nettoyé plus tard, au ramasse-miettes, dans une autre boucle que celle
    de ses connexions (« RuntimeError: Event loop is closed »).
    """
    client = _make_llm_provider_client()
    try:
        yield client
    finally:
        await client.aclose()


@pytest.fixture
def real_llm_detector(real_llm_provider_client: "LLMProviderClient") -> LLMDetector:
    """LLMDetector sans juge — câblé sur le vrai LLMProviderClient.

    Nécessite LLM_ENABLED=true et une clé API valide dans .env.
    Tous les tests qui utilisent cette fixture doivent être marqués
    @pytest.mark.integration pour être exclus par défaut.
    """
    return LLMDetector(
        client=real_llm_provider_client,
        injection_filter=InjectionFilter(),
        output_verifier=OutputVerifier(),
    )


@pytest.fixture
def real_llm_detector_with_judge(real_llm_provider_client: "LLMProviderClient") -> LLMDetector:
    """LLMDetector avec LLMInjectionJudge activé — même client partagé (FO3).

    Le juge et le détecteur partagent le même LLMProviderClient : les deux appels
    LLM partent en parallèle via asyncio.gather dans LLMDetector.detect().
    """
    return LLMDetector(
        client=real_llm_provider_client,
        injection_filter=InjectionFilter(),
        output_verifier=OutputVerifier(),
        judge=LLMInjectionJudge(client=real_llm_provider_client),
    )
