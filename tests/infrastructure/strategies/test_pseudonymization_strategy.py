"""Tests unitaires de PseudonymizationStrategy."""
import hashlib

from anonymia.infrastructure.strategies.pseudonymization_strategy import (
    PseudonymizationStrategy,
)
from anonymia.service.entities.pii import PIISpan, PIIType


def _span(pii_type: PIIType, start: int, end: int, text: str) -> PIISpan:
    return PIISpan(
        type=pii_type, start=start, end=end, text=text,
        confidence=1.0, detector_name="regex",
    )


def test_no_spans_returns_unchanged_content() -> None:
    doc = PseudonymizationStrategy().apply("Texte propre.", [])
    assert doc.content == "Texte propre."
    assert doc.pii_count == {}
    assert doc.strategy == "pseudonymization"


def test_source_id_is_sha256_of_content() -> None:
    content = "test"
    doc = PseudonymizationStrategy().apply(content, [])
    assert doc.source_id == hashlib.sha256(content.encode()).hexdigest()


def test_same_person_twice_gets_same_pseudonym() -> None:
    content = "Alice Alice"
    spans = [
        _span(PIIType.PERSON, 0, 5, "Alice"),
        _span(PIIType.PERSON, 6, 11, "Alice"),
    ]
    doc = PseudonymizationStrategy().apply(content, spans)
    # "Alice" → "Jean Martin", les deux occurrences identiques
    assert doc.content == "Jean Martin Jean Martin"


def test_different_persons_get_different_pseudonyms() -> None:
    content = "Alice Bob"
    spans = [
        _span(PIIType.PERSON, 0, 5, "Alice"),
        _span(PIIType.PERSON, 6, 9, "Bob"),
    ]
    doc = PseudonymizationStrategy().apply(content, spans)
    # Alice → Jean Martin, Bob → Marie Dubois
    assert doc.content == "Jean Martin Marie Dubois"


def test_first_person_is_jean_martin() -> None:
    spans = [_span(PIIType.PERSON, 0, 5, "Alice")]
    doc = PseudonymizationStrategy().apply("Alice", spans)
    assert doc.content == "Jean Martin"


def test_non_person_pii_gets_label() -> None:
    content = "alice@test.fr"
    spans = [_span(PIIType.EMAIL, 0, 13, "alice@test.fr")]
    doc = PseudonymizationStrategy().apply(content, spans)
    assert doc.content == "[EMAIL_1]"


def test_same_email_twice_gets_same_label() -> None:
    content = "a@x.fr et a@x.fr"
    spans = [
        _span(PIIType.EMAIL, 0, 6, "a@x.fr"),
        _span(PIIType.EMAIL, 10, 16, "a@x.fr"),
    ]
    doc = PseudonymizationStrategy().apply(content, spans)
    assert doc.content == "[EMAIL_1] et [EMAIL_1]"


def test_pii_count_reflects_total_occurrences() -> None:
    content = "Pierre Pierre"
    spans = [
        _span(PIIType.PERSON, 0, 6, "Pierre"),
        _span(PIIType.PERSON, 7, 13, "Pierre"),
    ]
    doc = PseudonymizationStrategy().apply(content, spans)
    assert doc.pii_count[PIIType.PERSON] == 2


def test_unknown_span_not_pseudonymized() -> None:
    """UNKNOWN (ex : entité MISC spaCy) reste dans le texte source non modifié."""
    content = "Quelque chose de mystérieux."
    spans = [_span(PIIType.UNKNOWN, 0, 8, "Quelque")]
    doc = PseudonymizationStrategy().apply(content, spans)
    assert doc.content == content
    assert doc.pii_count == {}


def test_unknown_mixed_with_known_only_known_pseudonymized() -> None:
    content = "Alice foo_entity"
    spans = [
        _span(PIIType.PERSON, 0, 5, "Alice"),
        _span(PIIType.UNKNOWN, 6, 16, "foo_entity"),
    ]
    doc = PseudonymizationStrategy().apply(content, spans)
    assert doc.content == "Jean Martin foo_entity"
    assert PIIType.UNKNOWN not in doc.pii_count


def test_mixed_types_counted_separately() -> None:
    content = "alice@x.fr 0612345678"
    spans = [
        _span(PIIType.EMAIL, 0, 10, "alice@x.fr"),
        _span(PIIType.PHONE, 11, 21, "0612345678"),
    ]
    doc = PseudonymizationStrategy().apply(content, spans)
    assert doc.pii_count[PIIType.EMAIL] == 1
    assert doc.pii_count[PIIType.PHONE] == 1
