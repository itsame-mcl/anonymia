from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from anonymia.service.auth_service import MAX_PASSWORD_BYTES, MIN_PASSWORD_LENGTH
from anonymia.service.entities.user import UserRole

MAX_USERNAME_LENGTH: int = 64


class UserAdminOut(BaseModel):
    id: UUID
    username: str
    role: UserRole
    is_active: bool
    created_at: datetime


class CreateUserRequest(BaseModel):
    username: str = Field(max_length=MAX_USERNAME_LENGTH)
    password: str
    role: UserRole = UserRole.USER

    @field_validator("username")
    @classmethod
    def username_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Le nom d'utilisateur ne peut pas être vide.")
        return v

    @field_validator("password")
    @classmethod
    def password_within_bounds(cls, v: str) -> str:
        if len(v) < MIN_PASSWORD_LENGTH:
            raise ValueError(
                f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} caractères."
            )
        if len(v.encode()) > MAX_PASSWORD_BYTES:
            # Limite bcrypt : au-delà, le hash est tronqué (< 5) ou refusé (>= 5).
            raise ValueError(
                f"Le mot de passe ne peut pas dépasser {MAX_PASSWORD_BYTES} octets."
            )
        return v


class UpdateUserRequest(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None
