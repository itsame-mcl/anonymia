"""Client HTTP synchrone vers l'API Anonymia.

Utilise httpx (mode synchrone, compatible Streamlit). L'URL de base est lue
depuis la variable d'environnement ANONYMIA_API_URL, avec un fallback sur
http://localhost:8000.

Toutes les méthodes lèvent httpx.HTTPError en cas d'échec (réseau ou statut
4xx/5xx) : c'est aux pages de l'attraper et d'afficher un message.
"""

import os
from typing import Any

import httpx

_BASE_URL = os.getenv("ANONYMIA_API_URL", "http://localhost:8000")
_TIMEOUT = 30.0


class AnonymiaClient:
    """Une méthode par endpoint de l'API Anonymia."""

    def __init__(self, base_url: str = _BASE_URL) -> None:
        self._base = base_url.rstrip("/")

    def _request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        **kwargs: Any,  # noqa: ANN401 — arguments transmis tels quels à httpx (json, data, params)
    ) -> Any:  # noqa: ANN401 — JSON décodé : dict ou liste selon l'endpoint
        """Envoie la requête, lève sur statut d'erreur, renvoie le JSON (None si 204)."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = httpx.request(
            method, f"{self._base}{path}", headers=headers, timeout=_TIMEOUT, **kwargs
        )
        response.raise_for_status()
        return response.json() if response.content else None

    # ── Authentification ─────────────────────────────────────────────────────

    def login(self, username: str, password: str) -> dict:
        """Authentifie l'utilisateur ; retourne {"access_token": str, "token_type": str}."""
        return self._request(
            "POST", "/auth/token", data={"username": username, "password": password}
        )

    def me(self, token: str) -> dict:
        """Retourne {"username": str, "role": str} pour le token donné."""
        return self._request("GET", "/auth/me", token=token)

    def registration_status(self) -> bool:
        """True si l'inscription publique est ouverte (endpoint public)."""
        return bool(self._request("GET", "/auth/registration").get("open", False))

    def register(self, username: str, password: str) -> dict:
        """Crée un compte utilisateur public (rôle user)."""
        return self._request(
            "POST", "/auth/register", json={"username": username, "password": password}
        )

    # ── Détection et anonymisation ───────────────────────────────────────────

    def get_detectors(self, token: str) -> list[str]:
        """Retourne la liste des détecteurs disponibles sur cette instance."""
        return self._request("GET", "/detect/detectors", token=token)["detectors"]

    def detect_trace(
        self,
        token: str,
        content: str,
        strategy: str = "masking",
        enabled_detectors: list[str] | None = None,
    ) -> dict:
        """Lance la trace complète du pipeline (supervisor uniquement)."""
        return self._request(
            "POST",
            "/detect/trace",
            token=token,
            json={
                "content": content,
                "strategy": strategy,
                "enabled_detectors": enabled_detectors,
            },
        )

    def anonymize(self, token: str, content: str, strategy: str = "masking") -> dict:
        """Anonymise un texte (accessible à tous les utilisateurs authentifiés)."""
        return self._request(
            "POST", "/anonymize", token=token, json={"content": content, "strategy": strategy}
        )

    # ── Audit ────────────────────────────────────────────────────────────────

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
        filters = {"username": username, "date_from": date_from, "date_to": date_to}
        params = {"limit": limit, "offset": offset} | {k: v for k, v in filters.items() if v}
        return self._request("GET", "/audit", token=token, params=params)

    # ── Préférences ──────────────────────────────────────────────────────────

    def get_preferences(self, token: str) -> dict:
        """Retourne les préférences de l'utilisateur connecté."""
        return self._request("GET", "/users/preferences", token=token)

    def set_preferences(
        self,
        token: str,
        default_strategy: str,
        default_detectors: list[str] | None = None,
    ) -> dict:
        """Sauvegarde les préférences de l'utilisateur connecté."""
        return self._request(
            "PUT",
            "/users/preferences",
            token=token,
            json={"default_strategy": default_strategy, "default_detectors": default_detectors},
        )

    # ── Administration (admin uniquement) ────────────────────────────────────

    def admin_list_users(self, token: str) -> list[dict]:
        """Liste tous les comptes."""
        return self._request("GET", "/admin/users", token=token)

    def admin_create_user(
        self, token: str, username: str, password: str, role: str = "user"
    ) -> dict:
        """Crée un compte avec le rôle spécifié."""
        return self._request(
            "POST",
            "/admin/users",
            token=token,
            json={"username": username, "password": password, "role": role},
        )

    def admin_update_user(
        self,
        token: str,
        user_id: str,
        *,
        role: str | None = None,
        is_active: bool | None = None,
    ) -> dict:
        """Modifie le rôle ou l'état d'un compte (un champ laissé à None est inchangé)."""
        return self._request(
            "PATCH",
            f"/admin/users/{user_id}",
            token=token,
            json={"role": role, "is_active": is_active},
        )

    def admin_delete_user(self, token: str, user_id: str) -> None:
        """Supprime un compte et ses données associées."""
        self._request("DELETE", f"/admin/users/{user_id}", token=token)

    def admin_get_settings(self, token: str) -> dict:
        """Réglages applicatifs en vigueur."""
        return self._request("GET", "/admin/settings", token=token)

    def admin_update_settings(self, token: str, *, registration_open: bool) -> dict:
        """Ouvre ou ferme l'inscription publique."""
        return self._request(
            "PUT", "/admin/settings", token=token, json={"registration_open": registration_open}
        )
