from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from anonymia.infrastructure.llm.anonymization_output_verifier import LLMAnonymizationVerifier
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.strategies.llm_anonymization_strategy import (
    LLMAnonymizationStrategy,
)
from anonymia.infrastructure.strategies.masking_strategy import MaskingStrategy
from anonymia.infrastructure.strategies.pseudonymization_strategy import (
    PseudonymizationStrategy,
)
from anonymia.presentation.dependencies import (
    get_anonymization_service,
    get_current_user,
    get_detection_service,
    get_llm_client,
    require_supervisor,
)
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
from anonymia.service.interfaces.anonymization_strategy import AnonymizationStrategy

router = APIRouter(tags=["detection"])


def _select_strategy(name: str, llm_client: object = None) -> AnonymizationStrategy:
    """Résout le nom de stratégie en instance, en injectant le LLM si requis."""
    match name:
        case "masking":
            return MaskingStrategy()
        case "pseudonymization":
            return PseudonymizationStrategy()
        case "llm_direct":
            if llm_client is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        "La stratégie 'llm_direct' requiert un LLM configuré"
                        " (LLM_ENABLED=true)."
                    ),
                )
            return LLMAnonymizationStrategy(
                client=llm_client,  # type: ignore[arg-type]
                injection_filter=InjectionFilter(),
                output_verifier=LLMAnonymizationVerifier(),
            )
        case _:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Stratégie inconnue : {name!r}.",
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
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
    _current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> DetectResponse:
    result = await detection_service.detect_all(
        body.content, enabled_detectors=body.enabled_detectors
    )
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
    llm_client: Annotated[object, Depends(get_llm_client)],
    _supervisor: Annotated[CurrentUser, Depends(require_supervisor)],
) -> TraceResponse:
    """Pipeline complet avec trace de sécurité. Réservé aux superviseurs."""
    strategy = _select_strategy(body.strategy, llm_client=llm_client)

    available_names = set(detection_service.detector_names())
    if body.enabled_detectors is not None:
        effective_names = set(body.enabled_detectors) & available_names
        enabled_param: list[str] | None = list(effective_names)
    else:
        effective_names = available_names
        enabled_param = None

    detectors_active = {name: (name in effective_names) for name in available_names}

    detection = await detection_service.detect_all(body.content, enabled_detectors=enabled_param)

    if "llm" in effective_names:
        llm_threats, llm_verdict = detection_service.get_llm_trace()
    else:
        llm_threats, llm_verdict = [], None

    doc = await strategy.apply(body.content, list(detection.spans))

    # Trace FO3 : fallback déclenché et PII ayant fui (supervisor only)
    llm_anon_fallback = doc.strategy == "llm_direct_fallback"
    llm_anon_leaks: list[str] = []
    if hasattr(strategy, "last_verification") and strategy.last_verification is not None:
        llm_anon_leaks = strategy.last_verification.leaks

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
        llm_anon_fallback=llm_anon_fallback,
        llm_anon_leaks=llm_anon_leaks,
    )


@router.post("/anonymize", response_model=AnonymizeResponse)
async def anonymize(
    body: AnonymizeRequest,
    anonymization_service: Annotated[AnonymizationService, Depends(get_anonymization_service)],
    llm_client: Annotated[object, Depends(get_llm_client)],
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> AnonymizeResponse:
    strategy = _select_strategy(body.strategy, llm_client=llm_client)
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
        llm_anon_fallback=(doc.strategy == "llm_direct_fallback"),
    )
