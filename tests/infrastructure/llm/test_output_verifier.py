"""Tests unitaires de l'OutputVerifier (schéma text-based)."""

from anonymia.infrastructure.llm.output_verifier import OutputVerifier
from anonymia.service.entities.pii import PIIType


def _ov() -> OutputVerifier:
    return OutputVerifier()


_CONTENT = "Pierre Dupont habite à Lyon."


def test_valid_span_found_by_text() -> None:
    raw = {"spans": [{"text": "Pierre Dupont", "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert len(spans) == 1
    assert spans[0].type == PIIType.PERSON
    assert spans[0].text == "Pierre Dupont"
    assert spans[0].start == 0
    assert spans[0].end == 13


def test_text_not_in_content_rejected() -> None:
    raw = {"spans": [{"text": "Jean Martin", "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans == []


def test_empty_text_rejected() -> None:
    raw = {"spans": [{"text": "", "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans == []


def test_whitespace_only_text_rejected() -> None:
    raw = {"spans": [{"text": "   ", "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans == []


def test_punctuation_only_text_rejected() -> None:
    raw = {"spans": [{"text": ".", "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans == []


def test_leading_trailing_whitespace_stripped() -> None:
    raw = {"spans": [{"text": "  Pierre Dupont  ", "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert len(spans) == 1
    assert spans[0].text == "Pierre Dupont"


def test_multiple_occurrences_all_detected() -> None:
    content = "Lyon est une ville. Jean vit à Lyon."
    raw = {"spans": [{"text": "Lyon", "type": "LOCATION"}]}
    spans = _ov().verify(raw, content)
    assert len(spans) == 2
    assert spans[0].start == 0
    assert spans[1].start == content.index("Lyon", 5)


def test_overlapping_spans_second_rejected() -> None:
    raw = {
        "spans": [
            {"text": "Pierre Dupont", "type": "PERSON"},
            {"text": "Pierre", "type": "PERSON"},  # sous-ensemble du précédent, chevauche
        ]
    }
    spans = _ov().verify(raw, _CONTENT)
    assert len(spans) == 1
    assert spans[0].text == "Pierre Dupont"


def test_unknown_type_becomes_unknown_pii() -> None:
    raw = {"spans": [{"text": "Pierre Dupont", "type": "FOOBAR"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert len(spans) == 1
    assert spans[0].type == PIIType.UNKNOWN


def test_missing_spans_key_returns_empty() -> None:
    spans = _ov().verify({}, _CONTENT)
    assert spans == []


def test_spans_not_a_list_returns_empty() -> None:
    spans = _ov().verify({"spans": "invalid"}, _CONTENT)
    assert spans == []


def test_non_dict_item_in_list_rejected() -> None:
    raw = {"spans": ["invalid_item", {"text": "Pierre Dupont", "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert len(spans) == 1
    assert spans[0].start == 0


def test_confidence_default_085_when_missing() -> None:
    raw = {"spans": [{"text": "Pierre Dupont", "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans[0].confidence == 0.85


def test_confidence_read_from_span() -> None:
    raw = {"spans": [{"text": "Pierre Dupont", "type": "PERSON", "confidence": 0.6}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans[0].confidence == 0.6


def test_confidence_clamped_above_1() -> None:
    raw = {"spans": [{"text": "Pierre Dupont", "type": "PERSON", "confidence": 1.5}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans[0].confidence == 1.0


def test_confidence_clamped_below_0() -> None:
    raw = {"spans": [{"text": "Pierre Dupont", "type": "PERSON", "confidence": -0.2}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans[0].confidence == 0.0


def test_confidence_invalid_type_fallback() -> None:
    for bad in ("high", None, True, False, []):
        raw = {"spans": [{"text": "Pierre Dupont", "type": "PERSON", "confidence": bad}]}
        spans = _ov().verify(raw, _CONTENT)
        assert spans[0].confidence == 0.85, f"attendu fallback 0.85 pour confidence={bad!r}"


def test_detector_name_propagated() -> None:
    raw = {"spans": [{"text": "Pierre Dupont", "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT, detector_name="llm")
    assert spans[0].detector_name == "llm"


def test_duplicate_text_type_processed_once() -> None:
    raw = {
        "spans": [
            {"text": "Pierre Dupont", "type": "PERSON"},
            {"text": "Pierre Dupont", "type": "PERSON"},  # doublon
        ]
    }
    spans = _ov().verify(raw, _CONTENT)
    assert len(spans) == 1


def test_accented_text_found_correctly() -> None:
    content = "M. Gontrand Théodule, né le 12/05/1987 à Cherbourg."
    raw = {
        "spans": [
            {"text": "Gontrand Théodule", "type": "PERSON"},
            {"text": "12/05/1987", "type": "DATE_OF_BIRTH"},
            {"text": "Cherbourg", "type": "LOCATION"},
        ]
    }
    spans = _ov().verify(raw, content)
    assert len(spans) == 3
    assert spans[0].text == "Gontrand Théodule"
    assert content[spans[0].start : spans[0].end] == "Gontrand Théodule"
    assert spans[1].text == "12/05/1987"
    assert content[spans[1].start : spans[1].end] == "12/05/1987"
    assert spans[2].text == "Cherbourg"
    assert content[spans[2].start : spans[2].end] == "Cherbourg"
