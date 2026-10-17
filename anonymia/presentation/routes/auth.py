from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from anonymia.presentation.dependencies import (
    get_auth_service,
    get_current_user,
    rate_limit_auth,
)
from anonymia.presentation.rate_limit import RateLimitTicket
from anonymia.presentation.schemas.auth import RegisterRequest, TokenResponse, UserInfo
from anonymia.service.auth_service import AuthService
from anonymia.service.entities.user import CurrentUser
from anonymia.service.exceptions import AuthenticationError
from anonymia.settings import Settings, get_settings

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserInfo, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    # Limitation par IP avant toute autre dépendance : pas de BDD sollicitée
    # pour une requête rejetée.
    _ticket: Annotated[RateLimitTicket, Depends(rate_limit_auth)],
    settings: Annotated[Settings, Depends(get_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserInfo:
    """Inscription publique — uniquement si REGISTRATION_OPEN=true.

    Fermée par défaut : les comptes sont créés par un administrateur
    (POST /admin/users), ce qui évite qu'un inconnu consomme le quota LLM.
    """
    if not settings.registration_open:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inscription fermée : contactez un administrateur pour obtenir un compte.",
        )
    try:
        user = await auth_service.register(body.username, body.password)
    except AuthenticationError as exc:
        # Message générique : ne révèle pas si le nom d'utilisateur existe déjà.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Inscription impossible avec ces identifiants.",
        ) from exc
    return UserInfo(username=user.username, role=user.role)


@router.post("/token", response_model=TokenResponse)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    _ticket: Annotated[RateLimitTicket, Depends(rate_limit_auth)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    try:
        token = await auth_service.login(form.username, form.password)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserInfo)
async def me(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> UserInfo:
    return UserInfo(username=current_user.username, role=current_user.role)
