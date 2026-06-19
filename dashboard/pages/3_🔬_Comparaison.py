"""Comparaison interactive des détecteurs — FO2.

Permet de soumettre un texte, de déclarer les PII attendues (annotation manuelle),
et d'obtenir pour chaque détecteur des métriques de qualité :
TP, FP, FN, précision, rappel, F1.

Le matching annotation/détection utilise l'IoU (intersection sur union) avec
un seuil de 0,75 et exige la correspondance exacte du type de PII.

Note pédagogique : le regex ne détecte pas les PERSON — il obtiendra donc
FN = nombre de PERSON annotées, ce qui est attendu et non un bug.
"""

import os
import re
import sys

import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from api_client import AnonymiaClient

st.set_page_config(page_title="Comparaison — Anonymia", page_icon="🔬", layout="wide")

# ── Garde ─────────────────────────────────────────────────────────────────────

if "token" not in st.session_state:
    st.warning("Veuillez vous connecter depuis la page d'accueil.")
    st.stop()

if st.session_state.get("role") not in ("supervisor", "admin"):
    st.error("Accès réservé aux superviseurs.")
    st.stop()

token: str = st.session_state["token"]
client = AnonymiaClient()

# ── Détecteurs disponibles ────────────────────────────────────────────────────

@st.cache_data(ttl=300, show_spinner=False)
def _load_detectors(token: str) -> list[str]:
    try:
        return client.get_detectors(token)
    except Exception:
        return []

available_detectors = _load_detectors(token)
if not available_detectors:
    st.error("Impossible de récupérer la liste des détecteurs depuis l'API.")
    st.stop()

# ── Constantes ────────────────────────────────────────────────────────────────

PII_TYPES = [
    "PERSON", "LOCATION", "ORG", "EMAIL", "PHONE",
    "NIR", "IBAN", "DATE_OF_BIRTH", "LICENSE_PLATE", "ADDRESS_FULL",
]

_DETECTOR_BADGE: dict[str, str] = {
    "regex": "🔤",
    "llm": "🤖",
    "spacy": "🏷️",
}

_DETECTOR_COLORS: dict[str, str] = {
    "regex": "#4C78A8",
    "llm": "#F58518",
    "spacy": "#54A24B",
}

IOU_THRESHOLD = 0.75

# ── Helpers ───────────────────────────────────────────────────────────────────

def _iou(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    intersection = max(0, min(a_end, b_end) - max(a_start, b_start))
    union = max(a_end, b_end) - min(a_start, b_start)
    return intersection / union if union > 0 else 0.0


def _resolve_annotations(text: str, rows: list[dict]) -> list[dict]:
    """Localise toutes les occurrences de chaque PII annotée dans le texte."""
    spans: list[dict] = []
    for row in rows:
        ann_text = (row.get("Texte exact") or "").strip()
        pii_type = (row.get("Type PII") or "").strip()
        if not ann_text or not pii_type:
            continue
        for m in re.finditer(re.escape(ann_text), text):
            spans.append({
                "start": m.start(),
                "end": m.end(),
                "text": ann_text,
                "type": pii_type,
            })
    return spans


def _compute_metrics(
    annotations: list[dict],
    detected: list[dict],
    threshold: float = IOU_THRESHOLD,
) -> dict:
    """Calcule TP, FP, FN, précision, rappel et F1 pour un détecteur.

    Matching glouton : une annotation et un span ne sont appariés qu'une fois.
    Critères : même type PII + IoU ≥ threshold.
    """
    matched_ann: set[int] = set()
    matched_det: set[int] = set()

    for i, det in enumerate(detected):
        for j, ann in enumerate(annotations):
            if j in matched_ann:
                continue
            if ann["type"] != det["type"]:
                continue
            if _iou(ann["start"], ann["end"], det["start"], det["end"]) >= threshold:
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


def _det_label(name: str) -> str:
    return f"{_DETECTOR_BADGE.get(name, '❓')} {name}"

# ── Interface ─────────────────────────────────────────────────────────────────

st.title("🔬 Comparaison des détecteurs")
st.caption(
    "Soumettez un texte, sélectionnez les détecteurs à comparer, "
    "déclarez les PII attendues, puis obtenez les métriques de qualité par détecteur."
)

# ── Étape 1 : Saisie ─────────────────────────────────────────────────────────

with st.form("compare_form"):
    content = st.text_area(
        "Texte à analyser",
        height=180,
        placeholder="Saisissez un document contenant des données personnelles…",
        key="cmp_content",
    )
    selected = st.multiselect(
        "Détecteurs à comparer",
        options=available_detectors,
        default=available_detectors,
        format_func=_det_label,
    )
    submitted = st.form_submit_button("▶ Analyser", use_container_width=True)

if submitted:
    if not content.strip():
        st.warning("Le texte ne peut pas être vide.")
        st.stop()
    if not selected:
        st.warning("Sélectionnez au moins un détecteur.")
        st.stop()

    with st.spinner("Analyse en cours…"):
        try:
            result = client.detect_trace(
                token,
                content,
                strategy="masking",
                enabled_detectors=selected,
            )
            st.session_state["cmp_result"] = result
            st.session_state["cmp_text"] = content
            st.session_state["cmp_detectors"] = selected
        except Exception as exc:
            st.error(f"Erreur lors de l'analyse : {exc}")
            st.stop()

if "cmp_result" not in st.session_state:
    st.stop()

result: dict = st.session_state["cmp_result"]
text: str = st.session_state["cmp_text"]
active_detectors: list[str] = st.session_state["cmp_detectors"]
raw_spans: list[dict] = result.get("raw_spans", [])

st.divider()

# ── Résultats bruts par détecteur ─────────────────────────────────────────────

with st.expander("📋 Spans détectés par détecteur (avant résolution des chevauchements)"):
    cols = st.columns(len(active_detectors)) if len(active_detectors) > 1 else [st.container()]
    for col, det_name in zip(cols, active_detectors):
        det_spans = [s for s in raw_spans if s.get("detector_name") == det_name]
        with col:
            st.markdown(f"**{_det_label(det_name)}** — {len(det_spans)} span(s)")
            if det_spans:
                st.dataframe(
                    [
                        {
                            "Type": s["type"],
                            "Texte": s["text"],
                            "Confiance": f"{s['confidence']:.0%}",
                        }
                        for s in det_spans
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("Aucun span détecté.")

st.divider()

# ── Étape 2 : Annotation manuelle ────────────────────────────────────────────

st.subheader("📝 Annotation manuelle (vérité terrain)")
st.caption(
    "Saisissez le **texte exact** (casse comprise) de chaque PII attendue. "
    "Toutes les occurrences dans le document seront localisées automatiquement. "
    "— Rappel : le regex ne peut pas détecter PERSON ; un FN sur ce type est normal."
)

if "n_annotations" not in st.session_state:
    st.session_state["n_annotations"] = 3

# En-têtes des colonnes
h1, h2 = st.columns([3, 2])
h1.markdown("**Texte exact**")
h2.markdown("**Type de PII**")

for i in range(st.session_state["n_annotations"]):
    c1, c2 = st.columns([3, 2])
    with c1:
        st.text_input(
            f"Texte exact #{i + 1}",
            key=f"ann_text_{i}",
            label_visibility="collapsed",
            placeholder="ex : Pierre Dupont",
        )
    with c2:
        st.selectbox(
            f"Type #{i + 1}",
            options=PII_TYPES,
            key=f"ann_type_{i}",
            label_visibility="collapsed",
        )

col_add, col_del, _ = st.columns([1, 1, 4])
with col_add:
    if st.button("＋ Ligne"):
        st.session_state["n_annotations"] += 1
with col_del:
    if st.button("－ Ligne") and st.session_state["n_annotations"] > 1:
        last = st.session_state["n_annotations"] - 1
        st.session_state.pop(f"ann_text_{last}", None)
        st.session_state.pop(f"ann_type_{last}", None)
        st.session_state["n_annotations"] -= 1

annotation_rows = [
    {
        "Texte exact": st.session_state.get(f"ann_text_{i}", ""),
        "Type PII": st.session_state.get(f"ann_type_{i}", PII_TYPES[0]),
    }
    for i in range(st.session_state["n_annotations"])
]

compute = st.button("📊 Calculer les métriques", use_container_width=True, type="primary")

if not compute:
    st.stop()

# ── Étape 3 : Métriques ───────────────────────────────────────────────────────

annotations = _resolve_annotations(text, annotation_rows)

if not annotations:
    st.warning(
        "Aucune annotation valide. "
        "Vérifiez que le texte saisi correspond exactement "
        "au texte source (casse et espaces inclus)."
    )
    st.stop()

st.divider()
st.subheader(f"📊 Métriques — {len(annotations)} PII annotée(s) au total")

metrics: dict[str, dict] = {}
for det_name in active_detectors:
    det_spans = [
        {"start": s["start"], "end": s["end"], "type": s["type"], "text": s["text"]}
        for s in raw_spans
        if s.get("detector_name") == det_name
    ]
    metrics[det_name] = _compute_metrics(annotations, det_spans)

# Tableau récapitulatif
summary_rows = []
for det_name, m in metrics.items():
    summary_rows.append({
        "Détecteur": _det_label(det_name),
        "TP": m["tp"],
        "FP": m["fp"],
        "FN": m["fn"],
        "Précision": f"{m['precision']:.0%}",
        "Rappel": f"{m['recall']:.0%}",
        "F1": f"{m['f1']:.0%}",
    })
st.dataframe(summary_rows, use_container_width=True, hide_index=True)

# Graphique en barres groupées
fig = go.Figure(data=[
    go.Bar(
        name="Précision",
        x=[_det_label(d) for d in active_detectors],
        y=[metrics[d]["precision"] for d in active_detectors],
        marker_color="#4C78A8",
    ),
    go.Bar(
        name="Rappel",
        x=[_det_label(d) for d in active_detectors],
        y=[metrics[d]["recall"] for d in active_detectors],
        marker_color="#F58518",
    ),
    go.Bar(
        name="F1",
        x=[_det_label(d) for d in active_detectors],
        y=[metrics[d]["f1"] for d in active_detectors],
        marker_color="#54A24B",
    ),
])
fig.update_layout(
    barmode="group",
    yaxis={"tickformat": ".0%", "range": [0, 1.05], "title": "Score"},
    title=f"Précision / Rappel / F1 par détecteur (seuil IoU ≥ {IOU_THRESHOLD:.0%})",
    legend={"orientation": "h", "y": -0.25},
    margin={"t": 50, "b": 0},
)
st.plotly_chart(fig, use_container_width=True)

# ── Détail par type de PII ────────────────────────────────────────────────────

pii_types_present = sorted({a["type"] for a in annotations})
if len(pii_types_present) > 1:
    with st.expander("Détail par type de PII"):
        for pii_type in pii_types_present:
            type_annot = [a for a in annotations if a["type"] == pii_type]
            type_rows = []
            for det_name in active_detectors:
                type_spans = [
                    {"start": s["start"], "end": s["end"], "type": s["type"], "text": s["text"]}
                    for s in raw_spans
                    if s.get("detector_name") == det_name and s["type"] == pii_type
                ]
                m = _compute_metrics(type_annot, type_spans)
                type_rows.append({
                    "Détecteur": _det_label(det_name),
                    "Attendus": len(type_annot),
                    "TP": m["tp"],
                    "FP": m["fp"],
                    "FN": m["fn"],
                    "Rappel": f"{m['recall']:.0%}",
                    "Précision": f"{m['precision']:.0%}",
                })
            st.markdown(f"**{pii_type}** — {len(type_annot)} occurrence(s) annotée(s)")
            st.dataframe(type_rows, use_container_width=True, hide_index=True)
