"""Réglages applicatifs modifiables à chaud (politique d'inscription).

La valeur par défaut vient de l'environnement (REGISTRATION_OPEN) ; un
administrateur peut la surcharger sans redémarrage, et la surcharge est
persistée en base — donc partagée entre réplicas et conservée au redémarrage.

Mode dégradé : si la base est inaccessible, l'inscription est considérée
fermée (fail-closed) — un défaut de persistance ne doit jamais ouvrir une
porte d'entrée supplémentaire.
"""

import logging
from uuid import UUID

from anonymia.service.exceptions import PersistenceError
from anonymia.service.interfaces.app_settings_repository import AppSettingsRepository

logger = logging.getLogger(__name__)

REGISTRATION_OPEN_KEY: str = "registration_open"


class AppSettingsService:
    def __init__(self, repo: AppSettingsRepository, *, default_registration_open: bool) -> None:
        self._repo = repo
        self._default_registration_open = default_registration_open

    async def is_registration_open(self) -> bool:
        """True si l'inscription publique est ouverte (surcharge BDD, sinon environnement)."""
        try:
            value = await self._repo.get(REGISTRATION_OPEN_KEY)
        except PersistenceError:
            logger.error("app_settings_unavailable", extra={"fallback": "registration_closed"})
            return False
        if value is None:
            return self._default_registration_open
        return bool(value)

    async def set_registration_open(self, is_open: bool, *, updated_by: UUID) -> bool:
        """Ouvre ou ferme l'inscription publique ; journalise le changement."""
        await self._repo.set(REGISTRATION_OPEN_KEY, is_open, updated_by=updated_by)
        logger.warning(
            "registration_policy_changed",
            extra={"registration_open": is_open, "updated_by": str(updated_by)},
        )
        return is_open
