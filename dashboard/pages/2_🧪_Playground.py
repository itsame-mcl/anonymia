"""Playground Anonymia.

Accessible à tous les utilisateurs authentifiés.

Comportement différencié selon le rôle (polymorphisme de présentation) :

- **Superviseur / Admin** → appel à /detect/trace : trace complète du
  pipeline (filtre d'injection, spans par détecteur, verdict du juge LLM,
  indicateur de fallback).
- **Utilisateur** → appel à /anonymize : résultat simplifié (texte
  anonymisé + décompte des remplacements), sans exposer les mécanismes
  internes.

Les préférences utilisateur (stratégie par défaut, détecteurs) sont
chargées depuis l'API et pré-remplissent le formulaire.
"""

import html
import os
import sys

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

if not submitted:
    st.stop()

if not content.strip():
    st.warning("Le texte ne peut pas être vide.")
    st.stop()

# ── Appel API (branché sur le rôle) ──────────────────────────────────────────

with st.spinner("Analyse en cours…"):
    try:
        if is_supervisor:
            result = client.detect_trace(token, content, strategy=strategy)
        else:
            result = client.anonymize(token, content, strategy=strategy)
    except Exception as exc:
        st.error(f"Erreur lors de l'analyse : {exc}")
        st.stop()

st.divider()

# ── Vue simplifiée (utilisateurs) ────────────────────────────────────────────

if not is_supervisor:
    # /anonymize renvoie le champ "content" (AnonymizeResponse)
    anonymized: str = result.get("content", "")
    pii_count: dict = result.get("pii_count", {})
    total = sum(pii_count.values())

    st.subheader("✅ Document anonymisé")
    st.text_area("", value=anonymized, height=250, disabled=True, label_visibility="collapsed")

    if total:
        st.info(
            f"**{total} donnée(s) personnelle(s)** remplacée(s) "
            f"— stratégie : {_strategy_label(strategy)}"
        )
    else:
        st.info("Aucune donnée personnelle détectée dans ce texte.")
    st.stop()

# ── Vue trace complète (superviseurs / admins) ────────────────────────────────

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

    spans: list[dict] = result.get("spans", [])
    raw_spans: list[dict] = result.get("raw_spans", [])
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
