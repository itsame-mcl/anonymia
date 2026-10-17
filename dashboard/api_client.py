"""Client HTTP synchrone vers l'API Anonymia.

Utilise httpx.Client (mode synchrone, compatible Streamlit).
L'URL de base est lue depuis la variable d'environnement ANONYMIA_API_URL,
avec un fallback sur http://localhost:8000.
"""

import os

import httpx

_BASE_URL = os.getenv("ANONYMIA_API_URL", "http://localhost:8000")
_TIMEOUT = 30.0


class AnonymiaClient:
    """Encapsule les appels HTTP à l'API Anonymia."""

    def __init__(self, base_url: str = _BASE_URL) -> None:
        self._base = base_url.rstrip("/")

    def login(self, username: str, password: str) -> dict:
        """Authentifie l'utilisateur et retourne le token JWT.

        Retourne {"access_token": str, "token_type": str} ou lève httpx.HTTPError.
        """
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.post(
                f"{self._base}/auth/token",
                data={"username": username, "password": password},
            )
            resp.raise_for_status()
            return resp.json()

    def me(self, token: str) -> dict:
        """Retourne {"username": str, "role": str} pour le token donné."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.get(
                f"{self._base}/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def get_audit(
        self,
        token: str,
        *,
        username: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> list[dict]:
        """Retourne une page d'entrées d'audit (supervisor uniquement).

        L'API pagine (500 entrées au plus par appel) : le tableau de bord
        affiche la page la plus récente, affinable par les filtres.
        """
        params: dict = {"limit": limit, "offset": offset}
        if username:
            params["username"] = username
        if date_from:
            params["date_from"] = date_from
        if date_to:
            params["date_to"] = date_to

        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.get(
                f"{self._base}/audit",
                headers={"Authorization": f"Bearer {token}"},
                params=params,
            )
            resp.raise_for_status()
            return resp.json()

    def get_detectors(self, token: str) -> list[str]:
        """Retourne la liste des détecteurs disponibles sur cette instance."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.get(
                f"{self._base}/detect/detectors",
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()["detectors"]

    def detect(
        self,
        token: str,
        content: str,
        enabled_detectors: list[str] | None = None,
    ) -> dict:
        """Lance la détection PII et retourne {"spans": [...]}."""
        body: dict = {"content": content}
        if enabled_detectors is not None:
            body["enabled_detectors"] = enabled_detectors
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.post(
                f"{self._base}/detect",
                json=body,
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def detect_trace(
        self,
        token: str,
        content: str,
        strategy: str = "masking",
        enabled_detectors: list[str] | None = None,
    ) -> dict:
        """Lance la trace complète du pipeline (supervisor uniquement)."""
        body: dict = {"content": content, "strategy": strategy}
        if enabled_detectors is not None:
            body["enabled_detectors"] = enabled_detectors
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.post(
                f"{self._base}/detect/trace",
                json=body,
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def anonymize(
        self,
        token: str,
        content: str,
        strategy: str = "masking",
        enabled_detectors: list[str] | None = None,
    ) -> dict:
        """Anonymise un texte (accessible à tous les utilisateurs authentifiés)."""
        body: dict = {"content": content, "strategy": strategy}
        if enabled_detectors is not None:
            body["enabled_detectors"] = enabled_detectors
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.post(
                f"{self._base}/anonymize",
                json=body,
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def registration_status(self) -> bool:
        """True si l'inscription publique est ouverte (endpoint public)."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.get(f"{self._base}/auth/registration")
            resp.raise_for_status()
            return bool(resp.json().get("open", False))

    def register(self, username: str, password: str) -> dict:
        """Crée un compte utilisateur public (rôle user)."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.post(
                f"{self._base}/auth/register",
                json={"username": username, "password": password},
            )
            resp.raise_for_status()
            return resp.json()

    def get_preferences(self, token: str) -> dict:
        """Retourne les préférences de l'utilisateur connecté."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.get(
                f"{self._base}/users/preferences",
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def set_preferences(
        self,
        token: str,
        default_strategy: str,
        default_detectors: list[str] | None = None,
    ) -> dict:
        """Sauvegarde les préférences de l'utilisateur connecté."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.put(
                f"{self._base}/users/preferences",
                json={"default_strategy": default_strategy, "default_detectors": default_detectors},
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def admin_list_users(self, token: str) -> list[dict]:
        """Liste tous les comptes (admin uniquement)."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.get(
                f"{self._base}/admin/users",
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def admin_create_user(
        self, token: str, username: str, password: str, role: str = "user"
    ) -> dict:
        """Crée un compte avec le rôle spécifié (admin uniquement)."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.post(
                f"{self._base}/admin/users",
                json={"username": username, "password": password, "role": role},
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def admin_update_user(
        self,
        token: str,
        user_id: str,
        *,
        role: str | None = None,
        is_active: bool | None = None,
    ) -> dict:
        """Modifie le rôle ou l'état d'un compte (admin uniquement)."""
        body: dict = {}
        if role is not None:
            body["role"] = role
        if is_active is not None:
            body["is_active"] = is_active
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.patch(
                f"{self._base}/admin/users/{user_id}",
                json=body,
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def admin_delete_user(self, token: str, user_id: str) -> None:
        """Supprime un compte et ses données associées (admin uniquement)."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.delete(
                f"{self._base}/admin/users/{user_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()

    def admin_get_settings(self, token: str) -> dict:
        """Réglages applicatifs en vigueur (admin uniquement)."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.get(
                f"{self._base}/admin/settings",
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()

    def admin_update_settings(self, token: str, *, registration_open: bool) -> dict:
        """Ouvre ou ferme l'inscription publique (admin uniquement)."""
        with httpx.Client(timeout=_TIMEOUT) as c:
            resp = c.put(
                f"{self._base}/admin/settings",
                json={"registration_open": registration_open},
                headers={"Authorization": f"Bearer {token}"},
            )
            resp.raise_for_status()
            return resp.json()
