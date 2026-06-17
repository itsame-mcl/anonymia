from typing import Annotated

from fastapi import APIRouter, Depends

from anonymia.infrastructure.strategies.masking_strategy import MaskingStrategy
from anonymia.infrastructure.strategies.pseudonymization_strategy import (
    PseudonymizationStrategy,
)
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
from anonymia.service.interfaces.anonymization_strategy import AnonymizationStrategy

router = APIRouter(tags=["detection"])


@router.post("/detect", response_model=DetectResponse)
async def detect(
    body: DetectRequest,
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
    _current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> DetectResponse:
    result = await detection_service.detect_all(body.content)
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
            for s in result.spans
        ]
    )


@router.post("/anonymize", response_model=AnonymizeResponse)
async def anonymize(
    body: AnonymizeRequest,
    anonymization_service: Annotated[AnonymizationService, Depends(get_anonymization_service)],
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> AnonymizeResponse:
    strategy: AnonymizationStrategy = (
        PseudonymizationStrategy() if body.strategy == "pseudonymization" else MaskingStrategy()
    )
    doc = await anonymization_service.anonymize(
        body.content,
        strategy=strategy,
        user_id=current_user.user_id,
    )
    return AnonymizeResponse(
        source_id=doc.source_id,
        content=doc.content,
        strategy=doc.strategy,
        pii_count=doc.pii_count,
    )
