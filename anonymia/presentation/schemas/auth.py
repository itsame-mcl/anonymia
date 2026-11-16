from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field

from anonymia.service.entities.user import UserRole
from anonymia.service.exceptions import InvalidPasswordError
from anonymia.service.passwords import check_password_policy

MAX_USERNAME_LENGTH: int = 64


def _username_not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("Le nom d'utilisateur ne peut pas être vide.")
    return value


def _password_within_policy(value: str) -> str:
    """Applique la politique du service dès la validation, pour un 422 explicite."""
    try:
        check_password_policy(value)
    except InvalidPasswordError as exc:
        raise ValueError(str(exc)) from exc
    return value


Username = Annotated[
    str, Field(max_length=MAX_USERNAME_LENGTH), AfterValidator(_username_not_blank)
]
Password = Annotated[str, AfterValidator(_password_within_policy)]


class RegisterRequest(BaseModel):
    username: Username
    password: Password


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserInfo(BaseModel):
    username: str
    role: UserRole
