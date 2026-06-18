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
    ) -> list[dict]:
        """Retourne la liste des entrées d'audit (supervisor uniquement)."""
        params: dict = {}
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
        """Lance la trace complète du pipeline (supervisor uniquement).

        Retourne detectors_active, injection_threats, llm_judge_verdict, spans,
        raw_spans, anonymized, strategy, pii_count.
        """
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
