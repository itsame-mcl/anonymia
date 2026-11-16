"""Routes d'administration. Réservées au rôle admin.

- Comptes : lister, créer avec un rôle choisi, modifier le rôle ou l'état,
  supprimer (/admin/users).
- Politique d'inscription publique : consulter, modifier (/admin/settings).

La suppression déclenche un ON DELETE CASCADE sur audit_entries et
user_preferences : les logs d'audit de l'utilisateur sont effacés avec
le compte, conformément au droit à l'effacement (RGPD art. 17).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from anonymia.presentation.dependencies import (
    get_app_settings_service,
    get_user_service,
    require_admin,
)
from anonymia.presentation.schemas.admin import (
    CreateUserRequest,
    UpdateUserRequest,
    UserAdminOut,
)
from anonymia.presentation.schemas.app_settings import AppSettingsOut, UpdateAppSettingsRequest
from anonymia.service.app_settings_service import AppSettingsService
from anonymia.service.entities.user import CurrentUser
from anonymia.service.exceptions import (
    InvalidPasswordError,
    SelfModificationError,
    UserAlreadyExistsError,
    UserNotFoundError,
)
from anonymia.service.user_service import UserService

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/users", response_model=list[UserAdminOut])
async def list_users(
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> list[UserAdminOut]:
    """Liste tous les comptes utilisateurs."""
    return [UserAdminOut.model_validate(u) for u in await user_service.list_users()]


@router.post("/users", response_model=UserAdminOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: CreateUserRequest,
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> UserAdminOut:
    """Crée un compte avec le rôle spécifié."""
    try:
        user = await user_service.create_user(body.username, body.password, body.role)
    except (UserAlreadyExistsError, InvalidPasswordError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return UserAdminOut.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserAdminOut)
async def update_user(
    user_id: UUID,
    body: UpdateUserRequest,
    current_admin: Annotated[CurrentUser, Depends(require_admin)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> UserAdminOut:
    """Modifie le rôle ou l'état d'activation d'un compte."""
    try:
        user = await user_service.update_user(
            user_id,
            acting_admin_id=current_admin.user_id,
            role=body.role,
            is_active=body.is_active,
        )
    except SelfModificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except UserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return UserAdminOut.model_validate(user)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: UUID,
    current_admin: Annotated[CurrentUser, Depends(require_admin)],
    user_service: Annotated[UserService, Depends(get_user_service)],
) -> None:
    """Supprime le compte et les données associées (RGPD — droit à l'effacement)."""
    try:
        await user_service.delete_user(user_id, acting_admin_id=current_admin.user_id)
    except SelfModificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except UserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/settings", response_model=AppSettingsOut)
async def get_app_settings(
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    app_settings: Annotated[AppSettingsService, Depends(get_app_settings_service)],
) -> AppSettingsOut:
    """Politique d'inscription en vigueur (surcharge BDD ou défaut d'environnement)."""
    return AppSettingsOut(registration_open=await app_settings.is_registration_open())


@router.put("/settings", response_model=AppSettingsOut)
async def update_app_settings(
    body: UpdateAppSettingsRequest,
    current_admin: Annotated[CurrentUser, Depends(require_admin)],
    app_settings: Annotated[AppSettingsService, Depends(get_app_settings_service)],
) -> AppSettingsOut:
    """Ouvre ou ferme l'inscription publique, sans redémarrage."""
    is_open = await app_settings.set_registration_open(
        body.registration_open, updated_by=current_admin.user_id
    )
    return AppSettingsOut(registration_open=is_open)
