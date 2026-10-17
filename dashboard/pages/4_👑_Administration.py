"""Page d'administration des utilisateurs.

Réservée au rôle admin. Permet de :
- Consulter la liste des comptes
- Créer un compte avec un rôle choisi
- Activer / désactiver un compte
- Supprimer un compte (RGPD — effacement + logs d'audit en cascade)
- Ouvrir ou fermer l'inscription publique, sans redémarrage de l'API

Note pédagogique : la suppression déclenche un ON DELETE CASCADE en base,
ce qui efface les entrées d'audit de l'utilisateur conformément au droit
à l'effacement (RGPD art. 17).
"""

import os
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from api_client import AnonymiaClient

st.set_page_config(page_title="Administration — Anonymia", page_icon="👑", layout="wide")

# ── Garde ─────────────────────────────────────────────────────────────────────

if "token" not in st.session_state:
    st.warning("Veuillez vous connecter depuis la page d'accueil.")
    st.stop()

if st.session_state.get("role") != "admin":
    st.error("Accès réservé aux administrateurs.")
    st.stop()

token: str = st.session_state["token"]
current_username: str = st.session_state.get("username", "")
client = AnonymiaClient()

st.title("👑 Administration")
st.caption("Gestion des comptes utilisateurs Anonymia.")

# ── Politique d'inscription ───────────────────────────────────────────────────

st.subheader("Inscription publique")

try:
    _app_settings: dict = client.admin_get_settings(token)
except Exception as exc:
    st.error(f"Impossible de charger les réglages : {exc}")
    _app_settings = {}

if _app_settings:
    _currently_open = bool(_app_settings.get("registration_open", False))
    st.caption(
        "Fermée : seuls les administrateurs créent des comptes (ci-dessous). "
        "Ouverte : toute personne peut créer un compte depuis la page d'accueil, "
        "et donc solliciter le LLM. Le changement est immédiat et persistant."
    )
    wanted_open = st.toggle(
        "Autoriser la création de compte depuis la page d'accueil",
        value=_currently_open,
        key="registration_open_toggle",
    )
    if wanted_open != _currently_open:
        try:
            result = client.admin_update_settings(token, registration_open=wanted_open)
            st.success(
                "✅ Inscription publique **ouverte**."
                if result.get("registration_open")
                else "✅ Inscription publique **fermée**."
            )
        except Exception as exc:
            st.error(f"Erreur lors de la mise à jour : {exc}")

st.divider()

# ── Chargement de la liste ────────────────────────────────────────────────────


@st.cache_data(ttl=10, show_spinner=False)
def _load_users(tok: str) -> list[dict]:
    return client.admin_list_users(tok)


try:
    users: list[dict] = _load_users(token)
except Exception as exc:
    st.error(f"Impossible de charger les utilisateurs : {exc}")
    st.stop()

# ── Tableau des utilisateurs ──────────────────────────────────────────────────

st.subheader(f"Comptes enregistrés ({len(users)})")

_ROLE_LABELS = {"user": "Utilisateur", "supervisor": "Superviseur", "admin": "Admin"}
_ROLE_EMOJI = {"user": "👤", "supervisor": "🔍", "admin": "👑"}


for u in users:
    uid: str = u["id"]
    uname: str = u["username"]
    urole: str = u["role"]
    is_active: bool = u["is_active"]
    is_self: bool = uname == current_username

    status_badge = "🟢" if is_active else "🔴"
    label = (
        f"{status_badge} **{uname}** — "
        f"{_ROLE_EMOJI.get(urole, '❓')} {_ROLE_LABELS.get(urole, urole)}"
    )
    if is_self:
        label += " *(vous)*"

    with st.expander(label, expanded=False):
        col_info, col_actions = st.columns([2, 3])

        with col_info:
            st.markdown(f"**ID** : `{uid}`")
            st.markdown(f"**Rôle** : {_ROLE_LABELS.get(urole, urole)}")
            st.markdown(f"**Statut** : {'actif' if is_active else '**désactivé**'}")
            st.markdown(f"**Créé le** : {u['created_at'][:10]}")

        with col_actions:
            if is_self:
                st.info("Vous ne pouvez pas modifier votre propre compte depuis cette interface.")
                continue

            # Changement de rôle
            new_role = st.selectbox(
                "Rôle",
                options=["user", "supervisor", "admin"],
                index=["user", "supervisor", "admin"].index(urole),
                format_func=lambda r: _ROLE_LABELS.get(r, r),
                key=f"role_{uid}",
            )
            if st.button("Enregistrer le rôle", key=f"save_role_{uid}"):
                try:
                    client.admin_update_user(token, uid, role=new_role)
                    st.cache_data.clear()
                    st.success(f"Rôle de {uname} mis à jour.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Erreur : {exc}")

            st.divider()

            # Activation / désactivation
            action_label = "Désactiver" if is_active else "Réactiver"
            action_icon = "🔴" if is_active else "🟢"
            if st.button(f"{action_icon} {action_label} le compte", key=f"toggle_{uid}"):
                try:
                    client.admin_update_user(token, uid, is_active=not is_active)
                    st.cache_data.clear()
                    st.success(f"Compte de {uname} {'désactivé' if is_active else 'réactivé'}.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Erreur : {exc}")

            # Suppression (RGPD)
            st.divider()
            st.caption(
                "⚠️ La suppression est irréversible. Les logs d'audit de cet "
                "utilisateur seront également effacés (RGPD art. 17)."
            )
            confirm_key = f"confirm_del_{uid}"
            confirm = st.text_input(
                f"Tapez **{uname}** pour confirmer la suppression",
                key=confirm_key,
                placeholder=uname,
            )
            if st.button("🗑️ Supprimer définitivement", key=f"del_{uid}", type="primary"):
                if confirm != uname:
                    st.warning("Le nom saisi ne correspond pas. Suppression annulée.")
                else:
                    try:
                        client.admin_delete_user(token, uid)
                        st.cache_data.clear()
                        st.success(f"Compte {uname} supprimé.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Erreur : {exc}")

# ── Création d'un compte ──────────────────────────────────────────────────────

st.divider()
st.subheader("Créer un compte")

with st.form("create_user_form"):
    new_username = st.text_input("Identifiant")
    new_password = st.text_input("Mot de passe", type="password", help="8 caractères minimum")
    new_role = st.selectbox(
        "Rôle",
        options=["user", "supervisor", "admin"],
        format_func=lambda r: _ROLE_LABELS.get(r, r),
    )
    create_submitted = st.form_submit_button("Créer", use_container_width=True, type="primary")

if create_submitted:
    if not new_username or not new_password:
        st.warning("Renseignez un identifiant et un mot de passe.")
    else:
        try:
            client.admin_create_user(token, new_username, new_password, new_role)
            st.cache_data.clear()
            st.success(f"✅ Compte **{new_username}** ({_ROLE_LABELS[new_role]}) créé.")
            st.rerun()
        except Exception as exc:
            st.error(f"Erreur lors de la création : {exc}")
