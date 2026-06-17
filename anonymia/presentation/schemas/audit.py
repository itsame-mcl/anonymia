from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    username: str | None
    timestamp: datetime
    source_hash: str
    pii_summary: dict[str, int]
    detectors_used: list[str]
    injection_attempt: bool
    strategy: str
