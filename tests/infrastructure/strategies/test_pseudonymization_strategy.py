"""Tests unitaires de PseudonymizationStrategy."""

import hashlib

from anonymia.infrastructure.strategies.pseudonymization_strategy import (
    _EMAIL_PSEUDONYMS,
    _LOCATION_PSEUDONYMS,
    _ORG_PSEUDONYMS,
    _PERSON_PSEUDONYMS,
    _PHONE_PSEUDONYMS,
    PseudonymizationStrategy,
)
from anonymia.service.entities.pii import PIISpan, PIIType


def _span(pii_type: PIIType, start: int, end: int, text: str) -> PIISpan:
    return PIISpan(
        type=pii_type,
        start=start,
        end=end,
        text=text,
        confidence=1.0,
        detector_name="regex",
    )


async def test_no_spans_returns_unchanged_content() -> None:
    doc = await PseudonymizationStrategy().apply("Texte propre.", [])
    assert doc.content == "Texte propre."
    assert doc.pii_count == {}
    assert doc.strategy == "pseudonymization"


async def test_source_id_is_sha256_of_content() -> None:
    content = "test"
    doc = await PseudonymizationStrategy().apply(content, [])
    assert doc.source_id == hashlib.sha256(content.encode()).hexdigest()


# ── PERSON ────────────────────────────────────────────────────────────────────


async def test_same_person_twice_gets_same_pseudonym() -> None:
    content = "Alice Alice"
    spans = [
        _span(PIIType.PERSON, 0, 5, "Alice"),
        _span(PIIType.PERSON, 6, 11, "Alice"),
    ]
    doc = await PseudonymizationStrategy().apply(content, spans)
    first = _PERSON_PSEUDONYMS[0]
    assert doc.content == f"{first} {first}"


async def test_different_persons_get_different_pseudonyms() -> None:
    content = "Alice Bob"
    spans = [
        _span(PIIType.PERSON, 0, 5, "Alice"),
        _span(PIIType.PERSON, 6, 9, "Bob"),
    ]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.content == f"{_PERSON_PSEUDONYMS[0]} {_PERSON_PSEUDONYMS[1]}"


async def test_first_person_is_first_in_list() -> None:
    spans = [_span(PIIType.PERSON, 0, 5, "Alice")]
    doc = await PseudonymizationStrategy().apply("Alice", spans)
    assert doc.content == _PERSON_PSEUDONYMS[0]


# ── EMAIL ─────────────────────────────────────────────────────────────────────


async def test_email_gets_realistic_pseudonym() -> None:
    content = "alice@test.fr"
    spans = [_span(PIIType.EMAIL, 0, 13, "alice@test.fr")]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.content == _EMAIL_PSEUDONYMS[0]
    assert "@example.fr" in doc.content


async def test_same_email_twice_gets_same_pseudonym() -> None:
    content = "a@x.fr et a@x.fr"
    spans = [
        _span(PIIType.EMAIL, 0, 6, "a@x.fr"),
        _span(PIIType.EMAIL, 10, 16, "a@x.fr"),
    ]
    doc = await PseudonymizationStrategy().apply(content, spans)
    pseudo = _EMAIL_PSEUDONYMS[0]
    assert doc.content == f"{pseudo} et {pseudo}"


# ── PHONE ─────────────────────────────────────────────────────────────────────


async def test_phone_gets_realistic_pseudonym() -> None:
    content = "0612345678"
    spans = [_span(PIIType.PHONE, 0, 10, "0612345678")]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.content == _PHONE_PSEUDONYMS[0]


# ── LOCATION ─────────────────────────────────────────────────────────────────


async def test_location_gets_city_pseudonym() -> None:
    content = "Paris"
    spans = [_span(PIIType.LOCATION, 0, 5, "Paris")]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.content == _LOCATION_PSEUDONYMS[0]


# ── ORG ───────────────────────────────────────────────────────────────────────


async def test_org_gets_org_pseudonym() -> None:
    content = "ACME Corp"
    spans = [_span(PIIType.ORG, 0, 9, "ACME Corp")]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.content == _ORG_PSEUDONYMS[0]


# ── Types à format fixe → label positionnel ──────────────────────────────────


async def test_nir_gets_positional_label() -> None:
    content = "185067505600132"
    spans = [_span(PIIType.NIR, 0, 15, "185067505600132")]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.content == "[NIR_1]"


async def test_iban_gets_positional_label() -> None:
    content = "FR76 3000 6000 0112 3456 7890 189"
    spans = [_span(PIIType.IBAN, 0, 33, "FR76 3000 6000 0112 3456 7890 189")]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.content == "[IBAN_1]"


# ── Cohérence globale ──────────────────────────────────────────────────────────


async def test_pii_count_reflects_total_occurrences() -> None:
    content = "Pierre Pierre"
    spans = [
        _span(PIIType.PERSON, 0, 6, "Pierre"),
        _span(PIIType.PERSON, 7, 13, "Pierre"),
    ]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.pii_count[PIIType.PERSON] == 2


async def test_unknown_span_not_pseudonymized() -> None:
    """UNKNOWN (ex : entité MISC spaCy) reste dans le texte source non modifié."""
    content = "Quelque chose de mystérieux."
    spans = [_span(PIIType.UNKNOWN, 0, 8, "Quelque")]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.content == content
    assert doc.pii_count == {}


async def test_unknown_mixed_with_known_only_known_pseudonymized() -> None:
    content = "Alice foo_entity"
    spans = [
        _span(PIIType.PERSON, 0, 5, "Alice"),
        _span(PIIType.UNKNOWN, 6, 16, "foo_entity"),
    ]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.content == f"{_PERSON_PSEUDONYMS[0]} foo_entity"
    assert PIIType.UNKNOWN not in doc.pii_count


async def test_mixed_types_counted_separately() -> None:
    content = "alice@x.fr 0612345678"
    spans = [
        _span(PIIType.EMAIL, 0, 10, "alice@x.fr"),
        _span(PIIType.PHONE, 11, 21, "0612345678"),
    ]
    doc = await PseudonymizationStrategy().apply(content, spans)
    assert doc.pii_count[PIIType.EMAIL] == 1
    assert doc.pii_count[PIIType.PHONE] == 1


async def test_overlapping_span_is_ignored() -> None:
    """Un span qui chevauche le précédent ne doit pas faire recopier la PII en clair."""
    content = "Pierre Dupont habite ici."
    person = _span(PIIType.PERSON, 0, 13, "Pierre Dupont")
    overlapping = _span(PIIType.LOCATION, 7, 20, "Dupont habite")
    doc = await PseudonymizationStrategy().apply(content, [person, overlapping])
    assert doc.content == f"{_PERSON_PSEUDONYMS[0]} habite ici."
    assert "Dupont" not in doc.content
    assert doc.pii_count == {PIIType.PERSON: 1}
