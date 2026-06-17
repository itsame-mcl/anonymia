from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends

from anonymia.presentation.dependencies import get_audit_service, require_supervisor
from anonymia.presentation.schemas.audit import AuditEntryOut
from anonymia.service.audit_service import AuditService
from anonymia.service.entities.user import CurrentUser

router = APIRouter(tags=["audit"])


@router.get("/audit", response_model=list[AuditEntryOut])
async def get_audit(
    _supervisor: Annotated[CurrentUser, Depends(require_supervisor)],
    audit_service: Annotated[AuditService, Depends(get_audit_service)],
    username: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
) -> list[AuditEntryOut]:
    """Consultation du journal d'audit. Réservé aux superviseurs et admins."""
    entries = await audit_service.find_entries(
        username=username,
        date_from=date_from,
        date_to=date_to,
    )
    return [AuditEntryOut.model_validate(e) for e in entries]
