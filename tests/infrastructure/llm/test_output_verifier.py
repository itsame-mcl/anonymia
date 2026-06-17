"""Tests unitaires de l'OutputVerifier."""
from anonymia.infrastructure.llm.output_verifier import OutputVerifier
from anonymia.service.entities.pii import PIIType


def _ov() -> OutputVerifier:
    return OutputVerifier()


_CONTENT = "Pierre Dupont habite à Lyon."


def test_valid_span_is_kept() -> None:
    raw = {"spans": [{"start": 0, "end": 13, "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert len(spans) == 1
    assert spans[0].type == PIIType.PERSON
    assert spans[0].text == "Pierre Dupont"


def test_offset_out_of_bounds_rejected() -> None:
    raw = {"spans": [{"start": 0, "end": 999, "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans == []


def test_start_equals_end_rejected() -> None:
    raw = {"spans": [{"start": 5, "end": 5, "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans == []


def test_negative_offset_rejected() -> None:
    raw = {"spans": [{"start": -1, "end": 5, "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans == []


def test_punctuation_only_text_rejected() -> None:
    raw = {"spans": [{"start": 13, "end": 14, "type": "PERSON"}]}
    # content[13:14] == " " — espace seul
    spans = _ov().verify(raw, _CONTENT)
    assert spans == []


def test_overlapping_span_rejected() -> None:
    raw = {
        "spans": [
            {"start": 0, "end": 13, "type": "PERSON"},
            {"start": 7, "end": 20, "type": "PERSON"},  # chevauche le précédent
        ]
    }
    spans = _ov().verify(raw, _CONTENT)
    assert len(spans) == 1
    assert spans[0].start == 0


def test_unknown_type_becomes_unknown_pii() -> None:
    raw = {"spans": [{"start": 0, "end": 13, "type": "FOOBAR"}]}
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
    raw = {"spans": ["invalid_item", {"start": 0, "end": 13, "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert len(spans) == 1
    assert spans[0].start == 0


def test_confidence_is_085() -> None:
    raw = {"spans": [{"start": 0, "end": 13, "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT)
    assert spans[0].confidence == 0.85


def test_detector_name_propagated() -> None:
    raw = {"spans": [{"start": 0, "end": 13, "type": "PERSON"}]}
    spans = _ov().verify(raw, _CONTENT, detector_name="llm")
    assert spans[0].detector_name == "llm"
