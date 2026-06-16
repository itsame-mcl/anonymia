from typing import Annotated

from fastapi import APIRouter, Depends

from anonymia.presentation.dependencies import (
    get_anonymization_service,
    get_current_user,
    get_detection_service,
)
from anonymia.presentation.schemas.detection import (
    AnonymizeRequest,
    AnonymizeResponse,
    DetectRequest,
    DetectResponse,
    PIISpanOut,
)
from anonymia.service.anonymization_service import AnonymizationService
from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.user import CurrentUser

router = APIRouter(tags=["detection"])


@router.post("/detect", response_model=DetectResponse)
async def detect(
    body: DetectRequest,
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
    _current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> DetectResponse:
    spans = await detection_service.detect_all(body.content)
    return DetectResponse(
        spans=[
            PIISpanOut(
                type=s.type,
                start=s.start,
                end=s.end,
                text=s.text,
                confidence=s.confidence,
                detector_name=s.detector_name,
            )
            for s in spans
        ]
    )


@router.post("/anonymize", response_model=AnonymizeResponse)
async def anonymize(
    body: AnonymizeRequest,
    anonymization_service: Annotated[AnonymizationService, Depends(get_anonymization_service)],
    _current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> AnonymizeResponse:
    doc = await anonymization_service.anonymize(body.content)
    return AnonymizeResponse(
        source_id=doc.source_id,
        content=doc.content,
        strategy=doc.strategy,
        pii_count=doc.pii_count,
    )
