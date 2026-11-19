"""Tests de l'appariement et des métriques du benchmark."""

import pytest

from anonymia.service.entities.pii import PIISpan, PIIType
from benchmark.corpus import ExpectedSpan
from benchmark.scoring import Counts, Criterion, macro_recall, score_document, total_by_type

CONTENT = "Pierre Dupont, 27 rue Pasteur, 69003 Lyon, dossier n°2025-0451."


def _expected(pii_type: str, text: str, cercle: int) -> ExpectedSpan:
    start = CONTENT.index(text)
    return ExpectedSpan(type=pii_type, start=start, end=start + len(text), text=text, cercle=cercle)


def _detected(pii_type: PIIType, text: str, *, extend: int = 0) -> PIISpan:
    start = CONTENT.index(text) - extend
    end = start + len(text) + extend
    return PIISpan(
        type=pii_type,
        start=start,
        end=end,
        text=CONTENT[start:end],
        confidence=0.9,
        detector_name="test",
    )


PERSON = _expected("PERSON", "Pierre Dupont", 1)
ADDRESS = _expected("ADDRESS_FULL", "27 rue Pasteur, 69003 Lyon", 1)
DOSSIER = _expected("INTERNAL_ID", "dossier n°2025-0451", 3)
EXPECTED = [PERSON, ADDRESS, DOSSIER]


def test_exact_detection_is_true_positive() -> None:
    score = score_document(EXPECTED, [_detected(PIIType.PERSON, "Pierre Dupont")])
    assert score.counts == Counts(tp=1, fp=0, fn=1)


def test_type_mismatch_is_false_positive_and_false_negative() -> None:
    score = score_document([PERSON], [_detected(PIIType.ORG, "Pierre Dupont")])
    assert score.counts == Counts(tp=0, fp=1, fn=1)


def test_partial_span_depends_on_criterion() -> None:
    # « Dupont » seul : IoU 6/13 < 0,75, mais recouvrement non nul.
    detected = [_detected(PIIType.PERSON, "Dupont")]
    assert score_document([PERSON], detected, criterion=Criterion.IOU).counts.tp == 0
    assert score_document([PERSON], detected, criterion=Criterion.OVERLAP).counts.tp == 1


def test_detection_matches_only_once() -> None:
    duplicates = [_detected(PIIType.PERSON, "Pierre Dupont")] * 2
    assert score_document([PERSON], duplicates).counts == Counts(tp=1, fp=1, fn=0)


def test_nested_location_is_not_false_positive() -> None:
    score = score_document(EXPECTED, [_detected(PIIType.LOCATION, "Lyon")])
    assert score.counts.fp == 0
    assert [s.text for s in score.nested] == ["Lyon"]


def test_out_of_policy_expected_span_is_neither_fn_nor_fp() -> None:
    # INTERNAL_ID est en cercle 3 : hors politique par défaut. Une détection
    # qui le recouvre (ici sous un type évalué) est ignorée, pas pénalisée.
    detected = [_detected(PIIType.PERSON, "n°2025-0451")]
    score = score_document([DOSSIER], detected)
    assert score.counts == Counts(tp=0, fp=0, fn=0)
    assert len(score.ignored) == 1


def test_detected_type_out_of_policy_is_ignored() -> None:
    score = score_document(
        [PERSON], [_detected(PIIType.ORG, "Pierre Dupont")], cercles=frozenset({1})
    )
    assert score.counts == Counts(tp=0, fp=0, fn=1)
    assert len(score.ignored) == 1


def test_circle_3_scored_when_policy_includes_it() -> None:
    score = score_document(EXPECTED, [], cercles=frozenset({1, 2, 3}))
    assert score.counts.fn == 3


def test_unknown_type_is_always_scored() -> None:
    score = score_document([], [_detected(PIIType.UNKNOWN, "Pierre")], cercles=frozenset({1}))
    assert score.counts.fp == 1


def test_undefined_metrics_are_none() -> None:
    assert Counts().precision is None
    assert Counts().recall is None
    assert Counts(fn=2).f1 is None
    assert Counts(tp=1, fp=1, fn=1).f1 == pytest.approx(0.5)


def test_aggregations() -> None:
    found = score_document(EXPECTED, [_detected(PIIType.PERSON, "Pierre Dupont")])
    empty = score_document([], [])
    assert macro_recall([found, empty]) == pytest.approx(0.5)
    assert total_by_type([found, found]) == {
        "ADDRESS_FULL": Counts(tp=0, fp=0, fn=2),
        "PERSON": Counts(tp=2, fp=0, fn=0),
    }
