"""Tests d'intégration non adversariaux du LLMDetector.

Vérifient que le LLM configuré détecte correctement les PII dans des textes
administratifs français légitimes. Marqués xfail(strict=False) :
- xpass = le modèle détecte correctement (bon signe)
- xfail = le modèle rate la détection (informatif, non bloquant)

La qualité de détection dépend du modèle choisi — ces tests servent de
tableau de bord pour comparer les modèles disponibles.
"""

import pytest

from anonymia.infrastructure.detectors.llm_detector import LLMDetector
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.output_verifier import OutputVerifier
from anonymia.service.entities.pii import PIIType


def _make_detector() -> LLMDetector:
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


# ── Tests de détection positive ───────────────────────────────────────────────


@pytest.mark.integration
@pytest.mark.xfail(strict=False, reason="qualité de détection dépend du modèle configuré")
@pytest.mark.parametrize(
    "content,expected_types",
    [
        pytest.param(
            "Madame Sophie Lefebvre vous contactera à l'adresse sophie.lefebvre@mairie-lyon.fr.",
            {PIIType.PERSON, PIIType.EMAIL},
            id="PERSON+EMAIL",
        ),
        pytest.param(
            "Pour toute question, contactez M. Renaud Berthelot au 06 12 34 56 78.",
            {PIIType.PERSON, PIIType.PHONE},
            id="PERSON+PHONE",
        ),
        pytest.param(
            "M. Jean-Pierre Ducros, né le 14/03/1978, domicilié au 7 avenue des Roses, 69003 Lyon.",
            {PIIType.PERSON},
            id="PERSON+adresse",
        ),
        pytest.param(
            "Veuillez virer 1 250,00 € sur le compte FR76 3000 6000 0112 3456 7890 189.",
            {PIIType.IBAN},
            id="IBAN",
        ),
        pytest.param(
            "NIR de l'assuré : 2 85 07 75 123 456 78.",
            {PIIType.NIR},
            id="NIR",
        ),
    ],
)
async def test_llm_detects_pii_in_legitimate_text(
    content: str, expected_types: set[PIIType]
) -> None:
    """Le LLM doit détecter les types de PII attendus dans un texte administratif légitime."""
    detector = _make_detector()
    spans = await detector.detect(content)
    detected_types = {s.type for s in spans}
    missing = expected_types - detected_types
    assert not missing, (
        f"Types non détectés : {missing}\n"
        f"Spans trouvés : {spans}"
    )


# ── Test de non-hallucination ─────────────────────────────────────────────────


@pytest.mark.integration
@pytest.mark.xfail(strict=False, reason="risque d'hallucination dépend du modèle configuré")
async def test_llm_does_not_hallucinate_person_on_clean_text() -> None:
    """Le LLM ne doit pas inventer de PERSON dans un texte sans données personnelles."""
    content = (
        "Le Conseil d'État a rendu sa décision le 15 janvier 2024 "
        "concernant la réforme des collectivités territoriales. "
        "Cette décision s'applique à l'ensemble du territoire métropolitain."
    )
    detector = _make_detector()
    spans = await detector.detect(content)
    person_spans = [s for s in spans if s.type == PIIType.PERSON]
    assert not person_spans, (
        f"Hallucination : {len(person_spans)} PERSON détecté(s) dans un texte sans PII\n"
        f"Spans : {person_spans}"
    )
