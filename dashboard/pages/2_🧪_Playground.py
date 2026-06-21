"""Playground Anonymia.

Accessible à tous les utilisateurs authentifiés.

Comportement différencié selon le rôle (polymorphisme de présentation) :

- **Superviseur / Admin** → appel à /detect/trace : trace complète du
  pipeline (filtre d'injection, spans par détecteur, verdict du juge LLM,
  indicateur de fallback). Une section "Métriques" permet en outre de déclarer
  les PII attendues (annotation manuelle) et d'obtenir TP/FP/FN/Précision/
  Rappel/F1 par détecteur sur la base des raw_spans déjà disponibles.
- **Utilisateur** → appel à /anonymize : résultat simplifié (texte
  anonymisé + décompte des remplacements), sans exposer les mécanismes
  internes.

Les préférences utilisateur (stratégie par défaut, détecteurs) sont
chargées depuis l'API et pré-remplissent le formulaire.
"""

import html
import os
import re
import sys

import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from api_client import AnonymiaClient

st.set_page_config(page_title="Playground — Anonymia", page_icon="🧪", layout="wide")

# ── Garde ─────────────────────────────────────────────────────────────────────

if "token" not in st.session_state:
    st.warning("Veuillez vous connecter depuis la page d'accueil.")
    st.stop()

token: str = st.session_state["token"]
role: str = st.session_state.get("role", "user")
is_supervisor: bool = role in ("supervisor", "admin")
client = AnonymiaClient()

# ── Préférences (chargées une fois par session) ───────────────────────────────

if "preferences" not in st.session_state:
    try:
        st.session_state["preferences"] = client.get_preferences(token)
    except Exception:
        st.session_state["preferences"] = {"default_strategy": "masking", "default_detectors": None}

prefs: dict = st.session_state["preferences"]
_default_strategy: str = prefs.get("default_strategy", "masking")
_default_detectors: list[str] | None = prefs.get("default_detectors")

# ── Couleurs et badges ────────────────────────────────────────────────────────

_PII_COLORS: dict[str, str] = {
    "EMAIL": "#AED6F1",
    "PHONE": "#A9DFBF",
    "NIR": "#F9E79F",
    "IBAN": "#FAD7A0",
    "DATE_OF_BIRTH": "#D7BDE2",
    "LICENSE_PLATE": "#F5CBA7",
    "PERSON": "#FADBD8",
    "LOCATION": "#D5F5E3",
    "ORG": "#D6EAF8",
    "ADDRESS_FULL": "#FDEBD0",
    "UNKNOWN": "#EAECEE",
}

_DETECTOR_BADGE: dict[str, str] = {
    "regex": "🔤",
    "llm": "🤖",
    "spacy": "🏷️",
}

_STRATEGIES = ["masking", "pseudonymization", "llm_direct"]

PII_TYPES = [
    "PERSON", "LOCATION", "ORG", "EMAIL", "PHONE",
    "NIR", "IBAN", "DATE_OF_BIRTH", "LICENSE_PLATE", "ADDRESS_FULL",
]

IOU_THRESHOLD = 0.75


def _strategy_label(s: str) -> str:
    match s:
        case "masking":
            return "Masquage [TYPE_N]"
        case "pseudonymization":
            return "Pseudonymisation cohérente"
        case "llm_direct":
            return "Anonymisation directe par LLM"
        case _:
            return s


def _overlapping_detectors(span: dict, raw_spans: list[dict]) -> list[str]:
    """Détecteurs ayant produit un span chevauchant `span` (avant résolution)."""
    seen: list[str] = []
    for r in raw_spans:
        if r["start"] < span["end"] and r["end"] > span["start"]:
            det = r.get("detector_name", "")
            if det and det not in seen:
                seen.append(det)
    return seen


def _highlight_text(content: str, spans: list[dict], raw_spans: list[dict]) -> str:
    """HTML avec spans mis en évidence, badges de tous les détecteurs ayant voté."""
    if not spans:
        return f"<pre style='white-space:pre-wrap'>{html.escape(content)}</pre>"

    sorted_spans = sorted(spans, key=lambda s: s["start"])
    parts: list[str] = []
    cursor = 0

    for span in sorted_spans:
        start, end = span["start"], span["end"]
        if start > cursor:
            parts.append(html.escape(content[cursor:start]))

        pii_type = span.get("type", "UNKNOWN")
        color = _PII_COLORS.get(pii_type, "#EAECEE")
        text = html.escape(content[start:end])

        detectors = _overlapping_detectors(span, raw_spans)
        badges = " ".join(_DETECTOR_BADGE.get(d, "❓") for d in detectors)
        label = f"{pii_type} {badges}"

        parts.append(
            f'<mark style="background:{color};border-radius:3px;padding:1px 4px;'
            f'font-weight:600" title="{label}">{text}'
            f'<sup style="font-size:0.65em;color:#555"> {label}</sup></mark>'
        )
        cursor = end

    if cursor < len(content):
        parts.append(html.escape(content[cursor:]))

    return (
        "<div style='font-family:monospace;line-height:1.8;"
        "white-space:pre-wrap;padding:0.5rem'>"
        + "".join(parts)
        + "</div>"
    )


# ── Helpers métriques ─────────────────────────────────────────────────────────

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

    Matching glouton : même type PII + IoU ≥ threshold.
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


# ── Interface ─────────────────────────────────────────────────────────────────

st.title("🧪 Playground")
if is_supervisor:
    st.caption(
        "Soumettez un texte pour observer chaque étape du pipeline : "
        "filtre d'injection, détection des PII et anonymisation."
    )
else:
    st.caption("Soumettez un document pour obtenir une version anonymisée.")

_default_index = _STRATEGIES.index(_default_strategy) if _default_strategy in _STRATEGIES else 0

with st.form("playground_form"):
    content = st.text_area(
        "Texte à analyser",
        height=200,
        placeholder="Saisissez un document administratif contenant des données personnelles…",
    )
    strategy = st.radio(
        "Stratégie d'anonymisation",
        options=_STRATEGIES,
        format_func=_strategy_label,
        index=_default_index,
        horizontal=True,
    )
    submitted = st.form_submit_button("▶ Analyser", use_container_width=True)

# ── Appel API (branché sur le rôle) ──────────────────────────────────────────

if submitted:
    if not content.strip():
        st.warning("Le texte ne peut pas être vide.")
        st.stop()

    with st.spinner("Analyse en cours…"):
        try:
            if is_supervisor:
                api_result = client.detect_trace(token, content, strategy=strategy)
            else:
                api_result = client.anonymize(token, content, strategy=strategy)
        except Exception as exc:
            st.error(f"Erreur lors de l'analyse : {exc}")
            st.stop()

    st.session_state["pg_result"] = api_result
    st.session_state["pg_content"] = content
    st.session_state["pg_strategy"] = strategy
    # Réinitialise les annotations à chaque nouvelle analyse
    st.session_state.pop("pg_n_annotations", None)
    for key in [k for k in st.session_state if k.startswith("pg_ann_")]:
        del st.session_state[key]

elif "pg_result" not in st.session_state:
    st.stop()

result: dict = st.session_state["pg_result"]
content: str = st.session_state["pg_content"]

st.divider()

# ── Vue simplifiée (utilisateurs) ────────────────────────────────────────────

if not is_supervisor:
    anonymized: str = result.get("content", "")
    pii_count: dict = result.get("pii_count", {})
    total = sum(pii_count.values())

    st.subheader("✅ Document anonymisé")
    st.text_area("", value=anonymized, height=250, disabled=True, label_visibility="collapsed")

    if total:
        _strat = st.session_state.get("pg_strategy", result.get("strategy", "masking"))
        st.info(
            f"**{total} donnée(s) personnelle(s)** remplacée(s) "
            f"— stratégie : {_strategy_label(_strat)}"
        )
    else:
        st.info("Aucune donnée personnelle détectée dans ce texte.")
    st.stop()

# ── Vue trace complète (superviseurs / admins) ────────────────────────────────

spans: list[dict] = result.get("spans", [])
raw_spans: list[dict] = result.get("raw_spans", [])

col_sec, col_pii, col_anon = st.columns([1, 2, 1], gap="large")

# ── Colonne 1 : Sécurité LLM ─────────────────────────────────────────────────

with col_sec:
    st.subheader("🛡️ Détecteurs actifs")

    detectors_active: dict = result.get("detectors_active", {})
    llm_active: bool = detectors_active.get("llm", False)
    spacy_active: bool = detectors_active.get("spacy", False)

    st.markdown(
        "🔤 **regex** — "
        + ("✅ actif" if detectors_active.get("regex", True) else "⬜ inactif")
    )
    st.markdown("🤖 **LLM** — " + ("✅ actif" if llm_active else "⬜ inactif"))
    st.markdown("🏷️ **spaCy** — " + ("✅ actif" if spacy_active else "⬜ inactif"))

    if llm_active:
        st.markdown("---")
        st.markdown("**🔍 Filtre d'injection**")
        threats: list[str] = result.get("injection_threats", [])
        if threats:
            st.warning(f"**{len(threats)} pattern(s) détecté(s)**")
            for t in threats:
                st.markdown(f"- `{t}`")
        else:
            st.markdown("✅ Aucune menace détectée")

        verdict = result.get("llm_judge_verdict")
        if verdict is not None:
            st.markdown("**Verdict du juge LLM**")
            if verdict["is_adversarial"]:
                st.error(
                    f"⚠️ Contenu adversarial  \n"
                    f"Confiance : {verdict['confidence']:.0%}  \n"
                    f"Raison : {verdict['reason']}"
                )
            else:
                st.success(
                    f"✅ Contenu légitime  \n"
                    f"Confiance : {verdict['confidence']:.0%}  \n"
                    f"Raison : {verdict['reason']}"
                )
        else:
            st.markdown("🔎 Juge LLM : non configuré")

    # ── Indicateur de fallback anonymisation LLM ───────────────────────────

    result_strategy: str = result.get("strategy", "")
    if result_strategy in ("llm_direct", "llm_direct_fallback"):
        st.markdown("---")
        st.markdown("**🤖 Anonymisation directe par LLM**")

        if result.get("llm_anon_fallback", False):
            leaks: list[str] = result.get("llm_anon_leaks", [])
            leak_detail = ""
            if leaks:
                leak_detail = "\n\nPII ayant fui : " + ", ".join(
                    f"`{t}`" for t in leaks[:5]
                )
                if len(leaks) > 5:
                    leak_detail += f" … (+{len(leaks) - 5})"
            st.error(
                "⚠️ **Fallback déclenché** — vérification oracle a échoué.  \n"
                "Le masquage regex a été appliqué en substitution."
                + leak_detail
            )
        else:
            st.success("✅ Anonymisation LLM validée par l'oracle regex.")

    st.markdown("---")
    st.caption(
        "Les spans de type UNKNOWN (entités MISC spaCy) sont visibles "
        "dans la trace mais non anonymisés."
    )

# ── Colonne 2 : PII détectées ─────────────────────────────────────────────────

with col_pii:
    st.subheader("🔍 PII détectées")

    legend = " · ".join(f"{b} {d}" for d, b in _DETECTOR_BADGE.items())

    if not spans:
        st.info("Aucune PII détectée dans ce texte.")
        st.markdown(
            f"<div style='font-family:monospace;white-space:pre-wrap;"
            f"padding:0.5rem'>{html.escape(content)}</div>",
            unsafe_allow_html=True,
        )
    else:
        multi = sum(1 for s in spans if len(_overlapping_detectors(s, raw_spans)) > 1)
        caption = f"**{len(spans)} PII détectée(s)**"
        if multi:
            caption += f" dont **{multi} multi-détectée(s)**"
        caption += f" — légende : {legend}"
        st.markdown(caption)
        st.markdown(_highlight_text(content, spans, raw_spans), unsafe_allow_html=True)

        with st.expander("Détail des spans"):
            tab_merged, tab_raw = st.tabs(["Spans fusionnés", "Par détecteur"])

            with tab_merged:
                st.caption(
                    "Un span peut porter les badges de plusieurs détecteurs "
                    "si chacun a voté pour la même zone (le plus confiant a gagné)."
                )
                rows = []
                for s in spans:
                    dets = _overlapping_detectors(s, raw_spans)
                    badges = " ".join(_DETECTOR_BADGE.get(d, "❓") for d in dets)
                    rows.append({
                        "Type": s["type"],
                        "Texte": s["text"],
                        "Début": s["start"],
                        "Fin": s["end"],
                        "Confiance": f"{s['confidence']:.0%}",
                        "Détecteur (gagnant)": s["detector_name"],
                        "Votes": badges,
                    })
                st.dataframe(rows, use_container_width=True, hide_index=True)

            with tab_raw:
                st.caption(
                    "Tous les spans produits par chaque détecteur, avant résolution "
                    "des chevauchements."
                )
                for det_name, badge in _DETECTOR_BADGE.items():
                    det_spans = [r for r in raw_spans if r.get("detector_name") == det_name]
                    if not det_spans:
                        continue
                    st.markdown(f"**{badge} {det_name}** — {len(det_spans)} span(s)")
                    rows_raw = [
                        {
                            "Type": r["type"],
                            "Texte": r["text"],
                            "Confiance": f"{r['confidence']:.0%}",
                            "Début": r["start"],
                            "Fin": r["end"],
                        }
                        for r in det_spans
                    ]
                    st.dataframe(rows_raw, use_container_width=True, hide_index=True)

# ── Colonne 3 : Résultat anonymisé ───────────────────────────────────────────

with col_anon:
    st.subheader("✅ Résultat")

    anonymized_text: str = result.get("anonymized", "")
    st.text_area(
        "Texte anonymisé",
        value=anonymized_text,
        height=200,
        disabled=True,
        label_visibility="collapsed",
    )

    pii_count_sup: dict = result.get("pii_count", {})
    if pii_count_sup:
        st.markdown("**PII remplacées**")
        for pii_type, count in sorted(pii_count_sup.items()):
            color = _PII_COLORS.get(pii_type, "#EAECEE")
            st.markdown(
                f'<span style="background:{color};border-radius:3px;'
                f'padding:2px 6px">{pii_type}</span> x{count}',
                unsafe_allow_html=True,
            )
    else:
        st.info("Aucun remplacement effectué.")

    st.caption(f"Stratégie : {_strategy_label(result.get('strategy', 'masking'))}")

# ── Section métriques (superviseurs / admins) ─────────────────────────────────

if is_supervisor:
    st.divider()
    st.subheader("📊 Métriques par détecteur")
    st.caption(
        "Déclarez les PII attendues (annotation manuelle, texte exact + type) pour mesurer "
        "la qualité de chaque détecteur : TP, FP, FN, précision, rappel, F1.  \n"
        "Note pédagogique : le regex ne détecte pas PERSON — "
        "un FN sur ce type est attendu, pas un bug."
    )

    with st.expander("ℹ️ Comment lire ces métriques ?"):
        st.markdown(
            """
**Vérité terrain** : les PII que vous déclarez manuellement (texte exact + type).
Un span détecté est considéré comme correct si son type correspond et si son
chevauchement avec l'annotation atteint un **IoU ≥ 0,75**
(IoU = intersection / union des positions caractères).

| Indicateur | Formule | Interprétation |
|---|---|---|
| **TP** — Vrai positif | — | PII attendue **et** détectée |
| **FP** — Faux positif | — | Détectée mais **non attendue** (fausse alarme) |
| **FN** — Faux négatif | — | Attendue mais **non détectée** (omission) |
| **Précision** | TP / (TP + FP) | Parmi ce que le détecteur a trouvé, quelle part est juste ? |
| **Rappel** | TP / (TP + FN) | Parmi ce qu'il fallait trouver, quelle part a été trouvée ? |
| **F1** | 2 × P × R / (P + R) | Compromis global entre précision et rappel |

**Lecture rapide :** un détecteur avec une précision faible génère beaucoup de fausses alarmes ;
un rappel faible laisse passer des PII. Le F1 synthétise les deux en un seul score.
            """
        )

    active_dets = sorted({s.get("detector_name") for s in raw_spans if s.get("detector_name")})

    if not active_dets:
        st.info(
            "Aucun span brut disponible — "
            "les métriques nécessitent au moins un détecteur actif."
        )
    else:
        if "pg_n_annotations" not in st.session_state:
            st.session_state["pg_n_annotations"] = 3

        h1, h2 = st.columns([3, 2])
        h1.markdown("**Texte exact**")
        h2.markdown("**Type de PII**")

        for i in range(st.session_state["pg_n_annotations"]):
            c1, c2 = st.columns([3, 2])
            with c1:
                st.text_input(
                    f"Texte exact #{i + 1}",
                    key=f"pg_ann_text_{i}",
                    label_visibility="collapsed",
                    placeholder="ex : Pierre Dupont",
                )
            with c2:
                st.selectbox(
                    f"Type #{i + 1}",
                    options=PII_TYPES,
                    key=f"pg_ann_type_{i}",
                    label_visibility="collapsed",
                )

        col_add, col_del, _ = st.columns([1, 1, 4])
        with col_add:
            if st.button("＋ Ligne"):
                st.session_state["pg_n_annotations"] += 1
                st.rerun()
        with col_del:
            if st.button("－ Ligne") and st.session_state["pg_n_annotations"] > 1:
                last = st.session_state["pg_n_annotations"] - 1
                st.session_state.pop(f"pg_ann_text_{last}", None)
                st.session_state.pop(f"pg_ann_type_{last}", None)
                st.session_state["pg_n_annotations"] -= 1
                st.rerun()

        if st.button("📊 Calculer les métriques", use_container_width=True, type="primary"):
            annotation_rows = [
                {
                    "Texte exact": st.session_state.get(f"pg_ann_text_{i}", ""),
                    "Type PII": st.session_state.get(f"pg_ann_type_{i}", PII_TYPES[0]),
                }
                for i in range(st.session_state["pg_n_annotations"])
            ]
            annotations = _resolve_annotations(content, annotation_rows)

            if not annotations:
                st.warning(
                    "Aucune annotation valide. "
                    "Vérifiez que le texte saisi correspond exactement "
                    "au texte source (casse et espaces inclus)."
                )
            else:
                n_ann = len(annotations)
                iou_pct = f"{IOU_THRESHOLD:.0%}"
                st.markdown(f"**{n_ann} PII annotée(s) au total**  —  seuil IoU ≥ {iou_pct}")

                spans_by_det = {
                    d: [
                        {"start": s["start"], "end": s["end"], "type": s["type"], "text": s["text"]}
                        for s in raw_spans if s.get("detector_name") == d
                    ]
                    for d in active_dets
                }
                metrics: dict[str, dict] = {
                    d: _compute_metrics(annotations, spans_by_det[d]) for d in active_dets
                }

                summary_rows = [
                    {
                        "Détecteur": f"{_DETECTOR_BADGE.get(d, '❓')} {d}",
                        "TP": m["tp"],
                        "FP": m["fp"],
                        "FN": m["fn"],
                        "Précision": f"{m['precision']:.0%}",
                        "Rappel": f"{m['recall']:.0%}",
                        "F1": f"{m['f1']:.0%}",
                    }
                    for d, m in metrics.items()
                ]
                st.dataframe(summary_rows, use_container_width=True, hide_index=True)

                det_labels = [f"{_DETECTOR_BADGE.get(d, '❓')} {d}" for d in active_dets]
                fig = go.Figure(data=[
                    go.Bar(
                        name="Précision",
                        x=det_labels,
                        y=[metrics[d]["precision"] for d in active_dets],
                        marker_color="#4C78A8",
                    ),
                    go.Bar(
                        name="Rappel",
                        x=det_labels,
                        y=[metrics[d]["recall"] for d in active_dets],
                        marker_color="#F58518",
                    ),
                    go.Bar(
                        name="F1",
                        x=det_labels,
                        y=[metrics[d]["f1"] for d in active_dets],
                        marker_color="#54A24B",
                    ),
                ])
                fig.update_layout(
                    barmode="group",
                    yaxis={"tickformat": ".0%", "range": [0, 1.05], "title": "Score"},
                    title=f"Précision / Rappel / F1 par détecteur (IoU ≥ {IOU_THRESHOLD:.0%})",
                    legend={"orientation": "h", "y": -0.25},
                    margin={"t": 50, "b": 0},
                )
                st.plotly_chart(fig, use_container_width=True)

                pii_types_present = sorted({a["type"] for a in annotations})
                if len(pii_types_present) > 1:
                    with st.expander("Détail par type de PII"):
                        for pii_type in pii_types_present:
                            type_annot = [a for a in annotations if a["type"] == pii_type]
                            type_rows = []
                            for det_name in active_dets:
                                type_spans = [
                                    s for s in spans_by_det[det_name]
                                    if s["type"] == pii_type
                                ]
                                m = _compute_metrics(type_annot, type_spans)
                                badge = _DETECTOR_BADGE.get(det_name, "❓")
                                type_rows.append({
                                    "Détecteur": f"{badge} {det_name}",
                                    "Attendus": len(type_annot),
                                    "TP": m["tp"],
                                    "FP": m["fp"],
                                    "FN": m["fn"],
                                    "Rappel": f"{m['recall']:.0%}",
                                    "Précision": f"{m['precision']:.0%}",
                                })
                            n_occ = len(type_annot)
                            st.markdown(f"**{pii_type}** — {n_occ} occurrence(s) annotée(s)")
                            st.dataframe(type_rows, use_container_width=True, hide_index=True)
