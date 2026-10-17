from typing import Annotated

from fastapi import APIRouter, Depends

from anonymia.presentation.dependencies import (
    get_anonymization_service,
    get_current_user,
    get_detection_service,
    get_llm_client,
    get_verified_user,
    rate_limit_processing,
    require_supervisor,
    select_strategy,
)
from anonymia.presentation.rate_limit import RateLimitTicket
from anonymia.presentation.schemas.detection import (
    AnonymizeRequest,
    AnonymizeResponse,
    DetectorsResponse,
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
from anonymia.service.interfaces.llm_client import LLMClient
from anonymia.settings import Settings, get_settings

router = APIRouter(tags=["detection"])


def _to_span_out(s: PIISpan) -> PIISpanOut:
    return PIISpanOut(
        type=s.type,
        start=s.start,
        end=s.end,
        text=s.text,
        confidence=s.confidence,
        detector_name=s.detector_name,
    )


@router.get("/detect/detectors", response_model=DetectorsResponse)
async def list_detectors(
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
    _current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> DetectorsResponse:
    """Liste les détecteurs disponibles sur cette instance."""
    return DetectorsResponse(detectors=detection_service.detector_names())


@router.post("/detect", response_model=DetectResponse)
async def detect(
    body: DetectRequest,
    # Auth vérifiée en BDD puis limitation de débit, avant toute dépendance coûteuse.
    _current_user: Annotated[CurrentUser, Depends(get_verified_user)],
    ticket: Annotated[RateLimitTicket, Depends(rate_limit_processing)],
    settings: Annotated[Settings, Depends(get_settings)],
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
) -> DetectResponse:
    result = await detection_service.detect_all(
        body.content, enabled_detectors=body.enabled_detectors
    )
    if result.injection_detected:
        ticket.penalize(settings.rate_limit_injection_penalty)
    return DetectResponse(spans=[_to_span_out(s) for s in result.spans])


@router.post("/detect/trace", response_model=TraceResponse)
async def detect_trace(
    body: TraceRequest,
    _supervisor: Annotated[CurrentUser, Depends(require_supervisor)],
    ticket: Annotated[RateLimitTicket, Depends(rate_limit_processing)],
    settings: Annotated[Settings, Depends(get_settings)],
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
    llm_client: Annotated[LLMClient | None, Depends(get_llm_client)],
) -> TraceResponse:
    """Pipeline complet avec trace de sécurité. Réservé aux superviseurs."""
    strategy = select_strategy(body.strategy, llm_client=llm_client)

    available_names = set(detection_service.detector_names())
    if body.enabled_detectors is not None:
        effective_names = set(body.enabled_detectors) & available_names
        enabled_param: list[str] | None = list(effective_names)
    else:
        effective_names = available_names
        enabled_param = None

    detectors_active = {name: (name in effective_names) for name in available_names}

    detection = await detection_service.detect_all(body.content, enabled_detectors=enabled_param)
    if detection.injection_detected:
        ticket.penalize(settings.rate_limit_injection_penalty)

    if "llm" in effective_names:
        llm_threats, llm_verdict = detection_service.get_llm_trace()
    else:
        llm_threats, llm_verdict = [], None

    doc = await strategy.apply(
        body.content,
        list(detection.spans),
        injection_suspected=detection.injection_detected,
    )

    # Trace FO2 : fallback déclenché et types de PII ayant fui (supervisor only)
    llm_anon_fallback = doc.used_fallback
    llm_anon_leaks = doc.leaks

    pii_count = {pii_type.value: count for pii_type, count in doc.pii_count.items()}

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
        llm_anon_fallback=llm_anon_fallback,
        llm_anon_leaks=llm_anon_leaks,
    )


@router.post("/anonymize", response_model=AnonymizeResponse)
async def anonymize(
    body: AnonymizeRequest,
    # Auth en premier : les dépendances sont résolues dans l'ordre de la
    # signature, on ne veut pas instancier les services avant le contrôle 401.
    current_user: Annotated[CurrentUser, Depends(get_verified_user)],
    ticket: Annotated[RateLimitTicket, Depends(rate_limit_processing)],
    settings: Annotated[Settings, Depends(get_settings)],
    anonymization_service: Annotated[AnonymizationService, Depends(get_anonymization_service)],
    llm_client: Annotated[LLMClient | None, Depends(get_llm_client)],
) -> AnonymizeResponse:
    strategy = select_strategy(body.strategy, llm_client=llm_client)
    doc = await anonymization_service.anonymize(
        body.content,
        strategy=strategy,
        user_id=current_user.user_id,
    )
    if doc.injection_detected:
        ticket.penalize(settings.rate_limit_injection_penalty)
    return AnonymizeResponse(
        source_id=doc.source_id,
        content=doc.content,
        strategy=doc.strategy,
        pii_count=doc.pii_count,
        llm_anon_fallback=doc.used_fallback,
    )
