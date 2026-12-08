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
    TraceRequest,
    TraceResponse,
)
from anonymia.service.anonymization_service import AnonymizationService
from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.user import CurrentUser
from anonymia.service.interfaces.llm_client import LLMClient

router = APIRouter(tags=["detection"])

# Convention : la dépendance d'authentification vient en premier dans chaque
# signature. FastAPI résout les dépendances dans l'ordre de déclaration ; on
# ne veut ni solliciter le pool BDD ni instancier les services avant le 401.


@router.get("/detect/detectors", response_model=DetectorsResponse)
async def list_detectors(
    _current_user: Annotated[CurrentUser, Depends(get_current_user)],
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
) -> DetectorsResponse:
    """Liste les détecteurs disponibles sur cette instance."""
    return DetectorsResponse(detectors=detection_service.detector_names())


@router.post("/detect", response_model=DetectResponse)
async def detect(
    body: DetectRequest,
    _current_user: Annotated[CurrentUser, Depends(get_verified_user)],
    ticket: Annotated[RateLimitTicket, Depends(rate_limit_processing)],
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
) -> DetectResponse:
    result = await detection_service.detect_all(
        body.content, enabled_detectors=body.enabled_detectors
    )
    if result.injection_detected:
        ticket.penalize_injection()
    return DetectResponse.model_validate(result, from_attributes=True)


@router.post("/detect/trace", response_model=TraceResponse)
async def detect_trace(
    body: TraceRequest,
    _supervisor: Annotated[CurrentUser, Depends(require_supervisor)],
    ticket: Annotated[RateLimitTicket, Depends(rate_limit_processing)],
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
    anonymization_service: Annotated[AnonymizationService, Depends(get_anonymization_service)],
    llm_client: Annotated[LLMClient | None, Depends(get_llm_client)],
) -> TraceResponse:
    """Pipeline complet avec trace de sécurité, sans audit. Réservé aux superviseurs."""
    strategy = select_strategy(body.strategy, llm_client=llm_client)
    trace = await anonymization_service.trace(
        body.content, strategy=strategy, enabled_detectors=body.enabled_detectors
    )
    detection, doc = trace.detection, trace.document
    if detection.injection_detected:
        ticket.penalize_injection()

    return TraceResponse.model_validate(
        {
            "detectors_active": {
                name: body.enabled_detectors is None or name in body.enabled_detectors
                for name in detection_service.detector_names()
            },
            "injection_threats": detection.injection_threats,
            "llm_judge_verdict": detection.judge_verdict,
            "spans": detection.spans,
            "raw_spans": detection.raw_spans,
            "anonymized": doc.content,
            "strategy": doc.strategy,
            "pii_count": doc.pii_count,
            # Trace FO2 : fallback déclenché et types de PII ayant fui.
            "llm_anon_fallback": doc.used_fallback,
            "llm_anon_leaks": doc.leaks,
        },
        from_attributes=True,
    )


@router.post("/anonymize", response_model=AnonymizeResponse)
async def anonymize(
    body: AnonymizeRequest,
    current_user: Annotated[CurrentUser, Depends(get_verified_user)],
    ticket: Annotated[RateLimitTicket, Depends(rate_limit_processing)],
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
        ticket.penalize_injection()
    return AnonymizeResponse(
        source_id=doc.source_id,
        content=doc.content,
        strategy=doc.strategy,
        pii_count=doc.pii_count,
        llm_anon_fallback=doc.used_fallback,
    )
