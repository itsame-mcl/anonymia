"""Préférences de l'utilisateur connecté (stratégie et détecteurs par défaut)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from anonymia.presentation.dependencies import get_current_user, get_preferences_service
from anonymia.presentation.schemas.preferences import (
    UpdatePreferencesRequest,
    UserPreferencesOut,
)
from anonymia.service.entities.user import CurrentUser
from anonymia.service.entities.user_preferences import UserPreferences
from anonymia.service.preferences_service import PreferencesService

router = APIRouter(prefix="/users", tags=["preferences"])


@router.get("/preferences", response_model=UserPreferencesOut)
async def get_preferences(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    preferences_service: Annotated[PreferencesService, Depends(get_preferences_service)],
) -> UserPreferencesOut:
    """Retourne les préférences enregistrées, ou les valeurs par défaut."""
    preferences = await preferences_service.get(current_user.user_id)
    return UserPreferencesOut.model_validate(preferences)


@router.put("/preferences", response_model=UserPreferencesOut)
async def update_preferences(
    body: UpdatePreferencesRequest,
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    preferences_service: Annotated[PreferencesService, Depends(get_preferences_service)],
) -> UserPreferencesOut:
    """Enregistre les préférences de l'utilisateur connecté."""
    saved = await preferences_service.save(
        UserPreferences(
            user_id=current_user.user_id,
            default_strategy=body.default_strategy,
            default_detectors=body.default_detectors,
        )
    )
    return UserPreferencesOut.model_validate(saved)
