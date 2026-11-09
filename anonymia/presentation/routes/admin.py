"""Routes d'administration des utilisateurs. Réservées au rôle admin.

Opérations disponibles :
- Lister tous les comptes (GET /admin/users)
- Créer un compte avec rôle choisi (POST /admin/users)
- Modifier le rôle ou l'état d'un compte (PATCH /admin/users/{user_id})
- Supprimer un compte + données associées — droit RGPD à l'effacement
  (DELETE /admin/users/{user_id})
- Consulter / modifier la politique d'inscription publique
  (GET, PUT /admin/settings)

La suppression déclenche un ON DELETE CASCADE sur audit_entries et
user_preferences : les logs d'audit de l'utilisateur sont effacés avec
le compte, conformément au droit à l'effacement (RGPD art. 17).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from anonymia.presentation.dependencies import (
    get_app_settings_service,
    get_auth_service,
    get_user_repository,
    require_admin,
)
from anonymia.presentation.schemas.admin import (
    CreateUserRequest,
    UpdateUserRequest,
    UserAdminOut,
)
from anonymia.presentation.schemas.app_settings import AppSettingsOut, UpdateAppSettingsRequest
from anonymia.service.app_settings_service import AppSettingsService
from anonymia.service.auth_service import AuthService
from anonymia.service.entities.user import CurrentUser
from anonymia.service.exceptions import AuthenticationError, PersistenceError
from anonymia.service.interfaces.user_repository import UserRepository

router = APIRouter(prefix="/admin", tags=["admin"])

_PERSISTENCE_ERROR = "Erreur interne de persistance."


def _user_out(user: object) -> UserAdminOut:
    from anonymia.service.entities.user import User

    assert isinstance(user, User)
    return UserAdminOut(
        id=user.id,
        username=user.username,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.get("/users", response_model=list[UserAdminOut])
async def list_users(
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
) -> list[UserAdminOut]:
    """Liste tous les comptes utilisateurs."""
    users = await user_repo.find_all()
    return [_user_out(u) for u in users]


@router.post("/users", response_model=UserAdminOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: CreateUserRequest,
    _admin: Annotated[CurrentUser, Depends(require_admin)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserAdminOut:
    """Crée un compte avec le rôle spécifié."""
    try:
        user = await auth_service.create_user(body.username, body.password, body.role)
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _user_out(user)


@router.patch("/users/{user_id}", response_model=UserAdminOut)
async def update_user(
    user_id: UUID,
    body: UpdateUserRequest,
    current_admin: Annotated[CurrentUser, Depends(require_admin)],
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
) -> UserAdminOut:
    """Modifie le rôle ou l'état d'activation d'un compte."""
    if user_id == current_admin.user_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Un administrateur ne peut pas modifier son propre compte via cette route.",
        )
    try:
        updated = await user_repo.update(user_id, role=body.role, is_active=body.is_active)
    except PersistenceError as exc:
        # Message fixe : le détail d'une erreur de persistance ne sort pas de l'API.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=_PERSISTENCE_ERROR
        ) from exc

    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable."
        )
    return _user_out(updated)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: UUID,
    current_admin: Annotated[CurrentUser, Depends(require_admin)],
    user_repo: Annotated[UserRepository, Depends(get_user_repository)],
) -> None:
    """Supprime le compte et les données associées (RGPD — droit à l'effacement)."""
    if user_id == current_admin.user_id:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Un administrateur ne peut pas supprimer son propre compte.",
        )
    try:
        deleted = await user_repo.delete(user_id)
    except PersistenceError as exc:
        # Message fixe : le détail d'une erreur de persistance ne sort pas de l'API.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=_PERSISTENCE_ERROR
        ) from exc

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Utilisateur introuvable."
        )


# ── Réglages applicatifs ──────────────────────────────────────────────────────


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
    try:
        is_open = await app_settings.set_registration_open(
            body.registration_open, updated_by=current_admin.user_id
        )
    except PersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=_PERSISTENCE_ERROR
        ) from exc
    return AppSettingsOut(registration_open=is_open)
