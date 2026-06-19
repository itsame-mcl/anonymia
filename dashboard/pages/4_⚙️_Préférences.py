"""Page de préférences utilisateur.

Accessible à tous les utilisateurs authentifiés.
Les paramètres sauvegardés ici sont appliqués par défaut dans le Playground.
"""

import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from api_client import AnonymiaClient

st.set_page_config(page_title="Préférences — Anonymia", page_icon="⚙️", layout="wide")

# ── Garde ─────────────────────────────────────────────────────────────────────

if "token" not in st.session_state:
    st.warning("Veuillez vous connecter depuis la page d'accueil.")
    st.stop()

token: str = st.session_state["token"]
client = AnonymiaClient()

# ── Chargement des données ────────────────────────────────────────────────────

try:
    prefs = client.get_preferences(token)
    current_strategy: str = prefs.get("default_strategy", "masking")
    current_detectors: list[str] | None = prefs.get("default_detectors")
except Exception as exc:
    st.warning(f"Impossible de charger vos préférences : {exc}")
    current_strategy = "masking"
    current_detectors = None

try:
    available_detectors: list[str] = client.get_detectors(token)
except Exception:
    available_detectors = ["regex"]

# ── Interface ─────────────────────────────────────────────────────────────────

st.title("⚙️ Préférences")
st.caption(
    "Personnalisez votre expérience Anonymia. "
    "Ces paramètres sont pré-remplis dans le Playground à chaque session."
)

_STRATEGIES = ["masking", "pseudonymization", "llm_direct"]
_STRATEGY_LABELS = {
    "masking": "Masquage [TYPE_N]",
    "pseudonymization": "Pseudonymisation cohérente",
    "llm_direct": "Anonymisation directe par LLM",
}
_default_idx = _STRATEGIES.index(current_strategy) if current_strategy in _STRATEGIES else 0

st.subheader("Stratégie d'anonymisation par défaut")
strategy_choice = st.radio(
    "Stratégie",
    options=_STRATEGIES,
    format_func=lambda s: _STRATEGY_LABELS.get(s, s),
    index=_default_idx,
    horizontal=True,
    label_visibility="collapsed",
)

st.subheader("Détecteurs actifs par défaut")
selected_detectors: list[str] | None

if len(available_detectors) <= 1:
    st.info("Un seul détecteur (regex) est disponible sur cette instance.")
    selected_detectors = None
else:
    all_selected = st.checkbox(
        "Activer tous les détecteurs disponibles", value=current_detectors is None
    )
    if all_selected:
        selected_detectors = None
    else:
        det_selection = st.multiselect(
            "Détecteurs à activer",
            options=available_detectors,
            default=current_detectors if current_detectors else available_detectors,
        )
        selected_detectors = det_selection if det_selection else None

st.divider()

if st.button("💾 Enregistrer mes préférences", use_container_width=True, type="primary"):
    try:
        client.set_preferences(token, strategy_choice, selected_detectors)
        # Invalider le cache de préférences dans le Playground
        st.session_state.pop("preferences", None)
        st.success("✅ Préférences enregistrées.")
    except Exception as exc:
        st.error(f"Erreur lors de la sauvegarde : {exc}")
