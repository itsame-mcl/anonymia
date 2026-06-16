"""Tests unitaires de AnonymizationService.

Illustre la composition service/service : AnonymizationService délègue la
détection à DetectionService et l'anonymisation à AnonymizationStrategy,
tous deux mockés ici.
"""
from unittest.mock import AsyncMock, MagicMock

from anonymia.service.anonymization_service import AnonymizationService
from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.entities.pii import PIISpan, PIIType


def _span(pii_type: PIIType, start: int, end: int, text: str) -> PIISpan:
    return PIISpan(
        type=pii_type, start=start, end=end, text=text,
        confidence=1.0, detector_name="mock",
    )


def _make_service(
    spans: list[PIISpan],
    doc: AnonymizedDocument,
) -> AnonymizationService:
    detection = AsyncMock()
    detection.detect_all.return_value = spans

    strategy = MagicMock()
    strategy.apply.return_value = doc

    return AnonymizationService(detection_service=detection, strategy=strategy)


async def test_anonymize_calls_detect_then_strategy() -> None:
    span = _span(PIIType.EMAIL, 0, 10, "a@test.com")
    doc = AnonymizedDocument(
        source_id="abc123", content="[EMAIL_1]", strategy="masking",
        pii_count={PIIType.EMAIL: 1},
    )
    svc = _make_service([span], doc)

    result = await svc.anonymize("a@test.com")

    assert result is doc
    svc._detection_service.detect_all.assert_awaited_once_with("a@test.com")
    svc._strategy.apply.assert_called_once_with("a@test.com", [span])


async def test_anonymize_no_spans_passes_empty_list_to_strategy() -> None:
    doc = AnonymizedDocument(
        source_id="abc123", content="texte propre", strategy="masking",
    )
    svc = _make_service([], doc)

    result = await svc.anonymize("texte propre")

    assert result is doc
    svc._strategy.apply.assert_called_once_with("texte propre", [])


async def test_anonymize_returns_strategy_result() -> None:
    doc = AnonymizedDocument(
        source_id="deadbeef", content="[NIR_1]", strategy="masking",
        pii_count={PIIType.NIR: 1},
    )
    svc = _make_service([_span(PIIType.NIR, 0, 15, "185067505600132")], doc)

    result = await svc.anonymize("185067505600132")

    assert result.source_id == "deadbeef"
    assert result.content == "[NIR_1]"
    assert result.pii_count == {PIIType.NIR: 1}
