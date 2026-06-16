from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from anonymia.presentation.dependencies import get_auth_service, get_current_user
from anonymia.presentation.schemas.auth import RegisterRequest, TokenResponse, UserInfo
from anonymia.service.auth_service import AuthService
from anonymia.service.entities.user import CurrentUser
from anonymia.service.exceptions import AuthenticationError

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserInfo, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest,
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserInfo:
    try:
        user = await auth_service.register(body.username, body.password)
    except AuthenticationError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return UserInfo(username=user.username, role=user.role)


@router.post("/token", response_model=TokenResponse)
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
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
