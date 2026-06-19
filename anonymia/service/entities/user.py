from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class UserRole(StrEnum):
    USER = "user"
    SUPERVISOR = "supervisor"
    ADMIN = "admin"


@dataclass(frozen=True, slots=True, kw_only=True)
class User:
    id: UUID
    username: str
    role: UserRole
    created_at: datetime
    is_active: bool = True


@dataclass(frozen=True, slots=True, kw_only=True)
class CurrentUser:
    """Identité de l'utilisateur authentifié, extraite du JWT sans aller en BDD."""

    user_id: UUID
    username: str
    role: UserRole
