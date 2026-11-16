from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from anonymia.presentation.schemas.auth import RegisterRequest
from anonymia.service.entities.user import UserRole


class UserAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    role: UserRole
    is_active: bool
    created_at: datetime


class CreateUserRequest(RegisterRequest):
    role: UserRole = UserRole.USER


class UpdateUserRequest(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None
