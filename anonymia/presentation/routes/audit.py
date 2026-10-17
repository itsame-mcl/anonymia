from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from anonymia.presentation.dependencies import get_audit_service, require_supervisor
from anonymia.presentation.schemas.audit import AuditEntryOut
from anonymia.service.audit_service import AuditService
from anonymia.service.entities.user import CurrentUser

router = APIRouter(tags=["audit"])

DEFAULT_AUDIT_PAGE_SIZE: int = 100
MAX_AUDIT_PAGE_SIZE: int = 500


@router.get("/audit", response_model=list[AuditEntryOut])
async def get_audit(
    _supervisor: Annotated[CurrentUser, Depends(require_supervisor)],
    audit_service: Annotated[AuditService, Depends(get_audit_service)],
    username: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_AUDIT_PAGE_SIZE)] = DEFAULT_AUDIT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditEntryOut]:
    """Consultation paginée du journal d'audit. Réservé aux superviseurs et admins."""
    entries = await audit_service.find_entries(
        username=username,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    return [AuditEntryOut.model_validate(e) for e in entries]
