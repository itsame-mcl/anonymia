"""Point d'entrée du dashboard Anonymia.

Page de connexion : stocke le JWT et le rôle dans st.session_state.
La navigation vers les autres pages est automatiquement gérée par Streamlit
(dossier pages/).

Lancement :
    streamlit run dashboard/app.py
"""

import streamlit as st

from api_client import AnonymiaClient

st.set_page_config(
    page_title="Anonymia — Dashboard",
    page_icon="🔏",
    layout="wide",
)

_client = AnonymiaClient()


def _do_login(username: str, password: str) -> None:
    try:
        token_data = _client.login(username, password)
        token = token_data["access_token"]
        me = _client.me(token)
        st.session_state["token"] = token
        st.session_state["username"] = me["username"]
        st.session_state["role"] = me["role"]
    except Exception as exc:
        st.error(f"Connexion échouée : {exc}")


def _show_login() -> None:
    st.title("🔏 Anonymia")
    st.subheader("Connexion")

    with st.form("login_form"):
        username = st.text_input("Identifiant")
        password = st.text_input("Mot de passe", type="password")
        submitted = st.form_submit_button("Se connecter")

    if submitted:
        if not username or not password:
            st.warning("Renseignez votre identifiant et votre mot de passe.")
        else:
            _do_login(username, password)
            if "token" in st.session_state:
                st.rerun()


def _show_home() -> None:
    role = st.session_state.get("role", "user")
    username = st.session_state.get("username", "")

    st.title("🔏 Anonymia — Dashboard")
    st.write(f"Connecté en tant que **{username}** (rôle : `{role}`)")

    st.markdown("""
Utilisez la barre de navigation à gauche pour accéder aux pages :

- **📊 Tableau de bord** — visualisation de l'activité d'anonymisation *(superviseur)*
- **🧪 Playground** — analysez un texte étape par étape *(superviseur)*
""")

    if st.button("Se déconnecter"):
        for key in ("token", "username", "role"):
            st.session_state.pop(key, None)
        st.rerun()


if "token" not in st.session_state:
    _show_login()
else:
    _show_home()
