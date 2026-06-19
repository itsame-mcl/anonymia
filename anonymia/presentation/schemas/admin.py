from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, field_validator

from anonymia.service.entities.user import UserRole


class UserAdminOut(BaseModel):
    id: UUID
    username: str
    role: UserRole
    is_active: bool
    created_at: datetime


class CreateUserRequest(BaseModel):
    username: str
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
    def password_min_length(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Le mot de passe doit contenir au moins 8 caractères.")
        return v


class UpdateUserRequest(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None
