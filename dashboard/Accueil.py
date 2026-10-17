"""Point d'entrée du dashboard Anonymia.

Page de connexion et d'enregistrement : stocke le JWT et le rôle dans
st.session_state. La navigation vers les autres pages est gérée par Streamlit
(dossier pages/).

Lancement :
    streamlit run dashboard/Accueil.py
"""

import httpx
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


def _registration_open() -> bool:
    """Fail-closed : en cas d'erreur, le formulaire d'inscription n'est pas proposé."""
    try:
        return _client.registration_status()
    except Exception:
        return False


def _show_login() -> None:
    st.title("🔏 Anonymia")

    if _registration_open():
        tab_login, tab_register = st.tabs(["Connexion", "Créer un compte"])
    else:
        (tab_login,) = st.tabs(["Connexion"])
        tab_register = None

    with tab_login:
        with st.form("login_form"):
            username = st.text_input("Identifiant")
            password = st.text_input("Mot de passe", type="password")
            login_submitted = st.form_submit_button("Se connecter", use_container_width=True)

        if login_submitted:
            if not username or not password:
                st.warning("Renseignez votre identifiant et votre mot de passe.")
            else:
                _do_login(username, password)
                if "token" in st.session_state:
                    st.rerun()

    if tab_register is None:
        st.caption("L'inscription publique est fermée : demandez un compte à un administrateur.")
        return

    with tab_register:
        st.caption("Créez un compte utilisateur pour accéder à l'anonymisation de documents.")
        with st.form("register_form"):
            reg_username = st.text_input("Identifiant souhaité")
            reg_password = st.text_input(
                "Mot de passe", type="password", help="8 caractères minimum"
            )
            reg_password2 = st.text_input("Confirmer le mot de passe", type="password")
            reg_submitted = st.form_submit_button("Créer mon compte", use_container_width=True)

        if reg_submitted:
            if not reg_username or not reg_password:
                st.warning("Renseignez un identifiant et un mot de passe.")
            elif reg_password != reg_password2:
                st.error("Les mots de passe ne correspondent pas.")
            else:
                try:
                    _client.register(reg_username, reg_password)
                    st.success(
                        "✅ Compte créé avec succès ! Rendez-vous dans l'onglet **Connexion**."
                    )
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code == 403:
                        st.info(
                            "L'inscription publique est fermée sur cette instance : "
                            "demandez un compte à un administrateur."
                        )
                    else:
                        st.error(f"Création échouée : {exc}")
                except Exception as exc:
                    st.error(f"Création échouée : {exc}")


def _show_home() -> None:
    role = st.session_state.get("role", "user")
    username = st.session_state.get("username", "")

    st.title("🔏 Anonymia — Dashboard")
    st.write(f"Connecté en tant que **{username}** (rôle : `{role}`)")

    is_supervisor = role in ("supervisor", "admin")
    playground_suffix = (
        " *(superviseur : trace complète + métriques par détecteur)*" if is_supervisor else ""
    )
    nav_lines = [
        "Utilisez la barre de navigation à gauche pour accéder aux pages :\n",
        f"- **🧪 Playground** — anonymisez un document{playground_suffix}",
        "- **⚙️ Préférences** — personnalisez vos paramètres par défaut",
    ]
    if role in ("supervisor", "admin"):
        nav_lines += [
            "- **📊 Tableau de bord** — visualisation de l'activité *(superviseur)*",
        ]
    if role == "admin":
        nav_lines.append("- **👑 Administration** — gestion des comptes *(admin)*")

    st.markdown("\n".join(nav_lines))

    if st.button("Se déconnecter"):
        for key in ("token", "username", "role", "preferences"):
            st.session_state.pop(key, None)
        st.rerun()


if "token" not in st.session_state:
    _show_login()
else:
    _show_home()
