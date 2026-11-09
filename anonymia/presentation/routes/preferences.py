"""Gestion des préférences utilisateur.

GET  /users/preferences — retourne les préférences (valeurs par défaut si non définies).
PUT  /users/preferences — sauvegarde/met à jour les préférences.
"""

from typing import Annotated

from fastapi import APIRouter, Depends

from anonymia.persistence.postgres_user_preferences_repository import (
    PostgresUserPreferencesRepository,
)
from anonymia.presentation.dependencies import (
    get_current_user,
    get_preferences_repository,
)
from anonymia.presentation.schemas.preferences import (
    UpdatePreferencesRequest,
    UserPreferencesOut,
)
from anonymia.service.entities.user import CurrentUser
from anonymia.service.entities.user_preferences import UserPreferences

router = APIRouter(prefix="/users", tags=["preferences"])

_DEFAULTS = UserPreferencesOut(default_strategy="masking", default_detectors=None)


@router.get("/preferences", response_model=UserPreferencesOut)
async def get_preferences(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    prefs_repo: Annotated[PostgresUserPreferencesRepository, Depends(get_preferences_repository)],
) -> UserPreferencesOut:
    """Retourne les préférences de l'utilisateur connecté (valeurs par défaut si non définies)."""
    prefs = await prefs_repo.get(current_user.user_id)
    if prefs is None:
        return _DEFAULTS
    return UserPreferencesOut(
        default_strategy=prefs.default_strategy,  # type: ignore[arg-type]
        default_detectors=prefs.default_detectors,
    )


@router.put("/preferences", response_model=UserPreferencesOut)
async def update_preferences(
    body: UpdatePreferencesRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    prefs_repo: Annotated[PostgresUserPreferencesRepository, Depends(get_preferences_repository)],
) -> UserPreferencesOut:
    """Sauvegarde les préférences de l'utilisateur connecté."""
    saved = await prefs_repo.upsert(
        UserPreferences(
            user_id=current_user.user_id,
            default_strategy=body.default_strategy,
            default_detectors=body.default_detectors,
        )
    )
    return UserPreferencesOut(
        default_strategy=saved.default_strategy,  # type: ignore[arg-type]
        default_detectors=saved.default_detectors,
    )
