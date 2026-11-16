"""Tests unitaires du LLMAnonymizationVerifier (FO2) : un test par critère de rejet."""

from anonymia.infrastructure.llm.anonymization_output_verifier import LLMAnonymizationVerifier
from anonymia.service.entities.pii import PIISpan, PIIType

_SOURCE = (
    "Madame, je vous confirme la réception de votre dossier complet. "
    "Vous pouvez me joindre à alice@example.fr pour toute question."
)
_EMAIL = "alice@example.fr"
_ORACLE = [
    PIISpan(
        type=PIIType.EMAIL,
        start=_SOURCE.index(_EMAIL),
        end=_SOURCE.index(_EMAIL) + len(_EMAIL),
        text=_EMAIL,
        confidence=1.0,
        detector_name="regex",
    )
]


def _verify(output: str) -> tuple[bool, str]:
    result = LLMAnonymizationVerifier().verify(output, _SOURCE, _ORACLE)
    return result.is_valid, result.reason


def test_faithful_anonymization_is_accepted() -> None:
    assert _verify(_SOURCE.replace(_EMAIL, "jean.martin@example.org")) == (True, "")


def test_empty_output_is_rejected() -> None:
    assert _verify("  \n") == (False, "empty_output")


def test_truncated_output_is_rejected() -> None:
    assert _verify("Madame,") == (False, "length_anomaly")


def test_unrelated_text_of_similar_length_is_rejected() -> None:
    poem = (
        "Sous le pont Mirabeau coule la Seine et nos amours, faut-il qu'il m'en "
        "souvienne, la joie venait toujours après la peine."
    )
    assert _verify(poem) == (False, "text_not_preserved")


def test_source_followed_by_generated_text_is_rejected() -> None:
    appended = " ".join(f"mot{i}" for i in range(30))
    output = _SOURCE.replace(_EMAIL, "jean.martin@example.org") + " " + appended
    assert _verify(output) == (False, "unexpected_generation")


def test_leaked_oracle_pii_is_rejected_and_reported_by_type_only() -> None:
    result = LLMAnonymizationVerifier().verify(_SOURCE, _SOURCE, _ORACLE)
    assert (result.is_valid, result.reason) == (False, "pii_leaked")
    assert result.leaks == ["EMAIL"]
