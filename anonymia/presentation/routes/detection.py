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
    require_supervisor,
)
from anonymia.presentation.schemas.detection import (
    AnonymizeRequest,
    AnonymizeResponse,
    DetectRequest,
    DetectResponse,
    JudgeVerdictOut,
    PIISpanOut,
    TraceRequest,
    TraceResponse,
)
from anonymia.service.anonymization_service import AnonymizationService
from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.pii import PIISpan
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


@router.post("/detect/trace", response_model=TraceResponse)
async def detect_trace(
    body: TraceRequest,
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
    _supervisor: Annotated[CurrentUser, Depends(require_supervisor)],
) -> TraceResponse:
    """Pipeline complet avec trace de sécurité. Réservé aux superviseurs."""
    strategy: AnonymizationStrategy = (
        PseudonymizationStrategy() if body.strategy == "pseudonymization" else MaskingStrategy()
    )

    active_names = set(detection_service.detector_names())
    detectors_active = {
        "regex": "regex" in active_names,
        "llm": "llm" in active_names,
        "spacy": "spacy" in active_names,
    }

    detection = await detection_service.detect_all(body.content)
    llm_threats, llm_verdict = detection_service.get_llm_trace()

    doc = strategy.apply(body.content, list(detection.spans))

    pii_count = {pii_type.value: count for pii_type, count in doc.pii_count.items()}

    def _to_span_out(s: PIISpan) -> PIISpanOut:
        return PIISpanOut(
            type=s.type,
            start=s.start,
            end=s.end,
            text=s.text,
            confidence=s.confidence,
            detector_name=s.detector_name,
        )

    return TraceResponse(
        detectors_active=detectors_active,
        injection_threats=llm_threats,
        llm_judge_verdict=(
            JudgeVerdictOut(
                is_adversarial=llm_verdict.is_adversarial,
                confidence=llm_verdict.confidence,
                reason=llm_verdict.reason,
            )
            if llm_verdict is not None
            else None
        ),
        spans=[_to_span_out(s) for s in detection.spans],
        raw_spans=[_to_span_out(s) for s in detection.raw_spans],
        anonymized=doc.content,
        strategy=doc.strategy,
        pii_count=pii_count,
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
