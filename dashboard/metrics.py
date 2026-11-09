"""Calcul des métriques de qualité par détecteur (FO4 — Playground).

Module pur (aucune dépendance Streamlit) : sépare le calcul de l'affichage,
ce qui le rend testable unitairement (tests/dashboard/test_metrics.py).

Principe : l'utilisateur annote manuellement les PII attendues (texte exact
+ type) ; chaque annotation est localisée dans le document source, puis
comparée aux spans produits par chaque détecteur. Un span détecté est un
vrai positif si son type correspond et si son chevauchement de positions
atteint IOU_THRESHOLD.
"""

import re

# Seuil de chevauchement (intersection/union des positions caractères)
# au-delà duquel un span détecté est considéré comme correspondant à
# une annotation. 0.75 tolère un léger décalage de frontière (article,
# ponctuation) sans accepter les correspondances partielles.
IOU_THRESHOLD = 0.75


def iou(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    """Intersection sur union de deux intervalles de caractères [start, end)."""
    intersection = max(0, min(a_end, b_end) - max(a_start, b_start))
    union = max(a_end, b_end) - min(a_start, b_start)
    return intersection / union if union > 0 else 0.0


def resolve_annotations(text: str, rows: list[dict]) -> list[dict]:
    """Localise toutes les occurrences de chaque PII annotée dans le texte.

    Même approche text-first que l'OutputVerifier : l'utilisateur fournit le
    texte exact, les positions sont retrouvées par re.finditer — on ne demande
    jamais d'offsets à un humain (ni à un LLM).
    """
    spans: list[dict] = []
    for row in rows:
        ann_text = (row.get("Texte exact") or "").strip()
        pii_type = (row.get("Type PII") or "").strip()
        if not ann_text or not pii_type:
            continue
        for m in re.finditer(re.escape(ann_text), text):
            spans.append(
                {
                    "start": m.start(),
                    "end": m.end(),
                    "text": ann_text,
                    "type": pii_type,
                }
            )
    return spans


def compute_metrics(
    annotations: list[dict],
    detected: list[dict],
    threshold: float = IOU_THRESHOLD,
) -> dict:
    """Calcule TP, FP, FN, précision, rappel et F1 pour un détecteur.

    Matching glouton : chaque span détecté est apparié à la première
    annotation libre de même type dont l'IoU atteint le seuil. Une
    annotation ne peut être appariée qu'une fois (pas de double comptage).
    """
    matched_ann: set[int] = set()
    matched_det: set[int] = set()

    for i, det in enumerate(detected):
        for j, ann in enumerate(annotations):
            if j in matched_ann:
                continue
            if ann["type"] != det["type"]:
                continue
            if iou(ann["start"], ann["end"], det["start"], det["end"]) >= threshold:
                matched_ann.add(j)
                matched_det.add(i)
                break

    tp = len(matched_det)
    fp = len(detected) - tp
    fn = len(annotations) - len(matched_ann)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}
