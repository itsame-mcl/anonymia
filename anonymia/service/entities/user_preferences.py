from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class UserPreferences:
    user_id: UUID
    default_strategy: str = "masking"
    default_detectors: list[str] | None = None
