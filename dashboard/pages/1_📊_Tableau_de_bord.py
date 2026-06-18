"""Tableau de bord superviseur — visualisation de l'activité d'anonymisation.

Affiche : métriques globales, volumétrie quotidienne, distribution des types
de PII, répartition des stratégies et tableau des dernières entrées d'audit.
"""

import os
import sys
from collections import Counter, defaultdict
from datetime import date

import plotly.express as px
import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from api_client import AnonymiaClient

st.set_page_config(page_title="Tableau de bord — Anonymia", page_icon="📊", layout="wide")

# ── Garde : connexion + rôle ──────────────────────────────────────────────────

if "token" not in st.session_state:
    st.warning("Veuillez vous connecter depuis la page d'accueil.")
    st.stop()

if st.session_state.get("role") not in ("supervisor", "admin"):
    st.error("Accès réservé aux superviseurs.")
    st.stop()

token: str = st.session_state["token"]
client = AnonymiaClient()

# ── Filtres ───────────────────────────────────────────────────────────────────

st.title("📊 Tableau de bord")

with st.sidebar:
    st.header("Filtres")
    filter_username = st.text_input("Utilisateur (optionnel)")
    col_from, col_to = st.columns(2)
    with col_from:
        filter_from = st.date_input("Du", value=None)
    with col_to:
        filter_to = st.date_input("Au", value=None)
    refresh = st.button("🔄 Actualiser")


def _to_iso(d: date | None, *, end_of_day: bool = False) -> str | None:
    if not d:
        return None
    return f"{d.isoformat()}T23:59:59" if end_of_day else d.isoformat()


@st.cache_data(ttl=30, show_spinner="Chargement de l'historique…")
def _load_audit(
    token: str,
    username: str | None,
    date_from: str | None,
    date_to: str | None,
) -> list[dict]:
    return client.get_audit(
        token,
        username=username or None,
        date_from=date_from,
        date_to=date_to,
    )


if refresh:
    st.cache_data.clear()

try:
    entries = _load_audit(
        token,
        filter_username or None,
        _to_iso(filter_from) if filter_from else None,
        _to_iso(filter_to, end_of_day=True) if filter_to else None,
    )
except Exception as exc:
    st.error(f"Impossible de charger les données : {exc}")
    st.stop()

if not entries:
    st.info("Aucune entrée d'audit pour ces critères.")
    st.stop()

# ── Métriques globales ────────────────────────────────────────────────────────

total = len(entries)
injections = sum(1 for e in entries if e["injection_attempt"])
users = len({e["username"] for e in entries if e["username"]})

m1, m2, m3 = st.columns(3)
m1.metric("Traitements", total)
m2.metric("Tentatives d'injection", injections, delta=None)
m3.metric("Utilisateurs distincts", users)

st.divider()

# ── Volumétrie quotidienne ────────────────────────────────────────────────────

daily: dict[str, int] = defaultdict(int)
for e in entries:
    day = e["timestamp"][:10]
    daily[day] += 1

daily_sorted = dict(sorted(daily.items()))

fig_daily = px.bar(
    x=list(daily_sorted.keys()),
    y=list(daily_sorted.values()),
    labels={"x": "Date", "y": "Nombre de traitements"},
    title="Volumétrie quotidienne",
    color_discrete_sequence=["#4C78A8"],
)
fig_daily.update_layout(xaxis_tickangle=-30, margin={"t": 40, "b": 0})

# ── Distribution des types de PII ─────────────────────────────────────────────

pii_total: Counter = Counter()
for e in entries:
    for pii_type, count in (e.get("pii_summary") or {}).items():
        pii_total[pii_type] += count

fig_pii = px.bar(
    x=list(pii_total.values()),
    y=list(pii_total.keys()),
    orientation="h",
    labels={"x": "Occurrences", "y": "Type de PII"},
    title="Distribution des types de PII",
    color_discrete_sequence=["#F58518"],
)
fig_pii.update_layout(yaxis={"categoryorder": "total ascending"}, margin={"t": 40, "b": 0})

# ── Répartition des stratégies ────────────────────────────────────────────────

strat_counts: Counter = Counter(e["strategy"] for e in entries)

fig_strat = px.pie(
    names=list(strat_counts.keys()),
    values=list(strat_counts.values()),
    title="Stratégies d'anonymisation",
    color_discrete_sequence=px.colors.qualitative.Set2,
)
fig_strat.update_traces(textposition="inside", textinfo="percent+label")
fig_strat.update_layout(margin={"t": 40, "b": 0}, showlegend=False)

# ── Affichage en deux lignes ──────────────────────────────────────────────────

row1_left, row1_right = st.columns([2, 1])
with row1_left:
    st.plotly_chart(fig_daily, use_container_width=True)
with row1_right:
    st.plotly_chart(fig_strat, use_container_width=True)

st.plotly_chart(fig_pii, use_container_width=True)

st.divider()

# ── Tableau des 20 dernières entrées ─────────────────────────────────────────

st.subheader("Dernières entrées d'audit")

rows = []
for e in entries[:20]:
    ts = e["timestamp"][:19].replace("T", " ")
    pii_str = (
        ", ".join(f"{k} x{v}" for k, v in (e.get("pii_summary") or {}).items()) or "—"
    )
    rows.append(
        {
            "Date": ts,
            "Utilisateur": e.get("username") or "—",
            "PII détectées": pii_str,
            "Stratégie": e["strategy"],
            "Détecteurs": ", ".join(e.get("detectors_used") or []),
            "Injection": "⚠️" if e["injection_attempt"] else "✅",
        }
    )

st.dataframe(rows, use_container_width=True, hide_index=True)
