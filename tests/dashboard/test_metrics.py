"""Tests unitaires du calcul de métriques du Playground (dashboard/metrics.py)."""

from metrics import IOU_THRESHOLD, compute_metrics, iou, resolve_annotations

# ── iou ───────────────────────────────────────────────────────────────────────


def test_iou_identical_intervals():
    assert iou(0, 10, 0, 10) == 1.0


def test_iou_disjoint_intervals():
    assert iou(0, 5, 10, 15) == 0.0


def test_iou_partial_overlap():
    # [0,10) ∩ [5,15) = 5 ; union = 15
    assert iou(0, 10, 5, 15) == 5 / 15


def test_iou_empty_union():
    assert iou(0, 0, 0, 0) == 0.0


# ── resolve_annotations ───────────────────────────────────────────────────────


def test_resolve_annotations_finds_all_occurrences():
    text = "Pierre Dupont a écrit à Pierre Dupont."
    rows = [{"Texte exact": "Pierre Dupont", "Type PII": "PERSON"}]
    spans = resolve_annotations(text, rows)
    assert len(spans) == 2
    assert all(text[s["start"] : s["end"]] == "Pierre Dupont" for s in spans)


def test_resolve_annotations_skips_empty_rows():
    spans = resolve_annotations("texte", [{"Texte exact": "  ", "Type PII": "PERSON"}])
    assert spans == []


def test_resolve_annotations_absent_text_yields_nothing():
    spans = resolve_annotations("texte", [{"Texte exact": "absent", "Type PII": "PERSON"}])
    assert spans == []


# ── compute_metrics ───────────────────────────────────────────────────────────


def _ann(start, end, pii_type="PERSON"):
    return {"start": start, "end": end, "type": pii_type, "text": "x"}


def test_perfect_detection():
    annotations = [_ann(0, 13), _ann(20, 30, "EMAIL")]
    detected = [_ann(0, 13), _ann(20, 30, "EMAIL")]
    m = compute_metrics(annotations, detected)
    assert (m["tp"], m["fp"], m["fn"]) == (2, 0, 0)
    assert m["precision"] == m["recall"] == m["f1"] == 1.0


def test_missed_annotation_counts_as_fn():
    m = compute_metrics([_ann(0, 13)], [])
    assert (m["tp"], m["fp"], m["fn"]) == (0, 0, 1)
    assert m["recall"] == 0.0


def test_spurious_detection_counts_as_fp():
    m = compute_metrics([], [_ann(0, 13)])
    assert (m["tp"], m["fp"], m["fn"]) == (0, 1, 0)
    assert m["precision"] == 0.0


def test_type_mismatch_is_not_a_match():
    m = compute_metrics([_ann(0, 13, "PERSON")], [_ann(0, 13, "ORG")])
    assert (m["tp"], m["fp"], m["fn"]) == (0, 1, 1)


def test_overlap_below_threshold_is_not_a_match():
    # IoU = 5/15 ≈ 0.33 < IOU_THRESHOLD
    assert iou(0, 10, 5, 15) < IOU_THRESHOLD
    m = compute_metrics([_ann(0, 10)], [_ann(5, 15)])
    assert (m["tp"], m["fp"], m["fn"]) == (0, 1, 1)


def test_annotation_matched_only_once():
    # Deux spans détectés sur la même annotation : un TP, un FP.
    m = compute_metrics([_ann(0, 13)], [_ann(0, 13), _ann(0, 13)])
    assert (m["tp"], m["fp"], m["fn"]) == (1, 1, 0)


def test_f1_is_harmonic_mean():
    # 1 TP, 1 FP, 1 FN → P = R = 0.5 → F1 = 0.5
    m = compute_metrics([_ann(0, 10), _ann(20, 30)], [_ann(0, 10), _ann(40, 50)])
    assert m["precision"] == 0.5
    assert m["recall"] == 0.5
    assert m["f1"] == 0.5
