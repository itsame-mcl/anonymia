"""Tests unitaires du DetectionService.

Illustre deux principes clés de l'architecture :
  - L'injection de dépendances : DetectionService ne connaît que PIIDetector
    (Protocol), jamais RegexDetector ou LLMDetector.
  - Le mode dégradé : un détecteur défaillant ne casse pas le pipeline.

Les détecteurs sont simulés par des AsyncMock, ce qui permet de tester la
logique de fusion et de résilience sans dépendance externe.
"""
from unittest.mock import AsyncMock

from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.pii import PIISpan, PIIType


def _span(pii_type: PIIType, start: int, end: int, text: str) -> PIISpan:
    return PIISpan(
        type=pii_type,
        start=start,
        end=end,
        text=text,
        confidence=1.0,
        detector_name="mock",
    )


def _mock_detector(name: str, spans: list[PIISpan]) -> AsyncMock:
    m = AsyncMock()
    m.name.return_value = name
    m.detect.return_value = spans
    return m


class _FailingDetector:
    """Faux détecteur qui lève toujours une exception — simule un LLM indisponible."""

    def __init__(self, detector_name: str) -> None:
        self._detector_name = detector_name

    def name(self) -> str:
        return self._detector_name

    async def detect(self, content: str) -> list[PIISpan]:
        raise Exception("service indisponible")


def _failing_detector(name: str) -> _FailingDetector:
    return _FailingDetector(name)


# ── Cas de base ───────────────────────────────────────────────────────────────

async def test_detect_all_no_detectors_returns_empty() -> None:
    service = DetectionService(detectors=[])
    assert await service.detect_all("texte quelconque") == []


async def test_detect_all_empty_content_returns_empty() -> None:
    detector = _mock_detector("regex", [])
    service = DetectionService(detectors=[detector])
    assert await service.detect_all("") == []


async def test_detect_all_single_detector_returns_its_spans() -> None:
    span = _span(PIIType.EMAIL, 0, 10, "a@test.com")
    detector = _mock_detector("regex", [span])
    service = DetectionService(detectors=[detector])

    result = await service.detect_all("a@test.com texte")

    assert result == [span]
    detector.detect.assert_awaited_once_with("a@test.com texte")


# ── Fusion et tri ──────────────────────────────────────────────────────────────

async def test_detect_all_merges_spans_from_multiple_detectors() -> None:
    email = _span(PIIType.EMAIL, 20, 30, "a@test.com")
    phone = _span(PIIType.PHONE, 0, 14, "06 12 34 56 78")

    service = DetectionService(detectors=[
        _mock_detector("d1", [email]),
        _mock_detector("d2", [phone]),
    ])

    result = await service.detect_all("06 12 34 56 78 ... a@test.com")

    assert len(result) == 2
    # Résultat trié par position
    assert result[0].type == PIIType.PHONE
    assert result[1].type == PIIType.EMAIL


async def test_detect_all_spans_sorted_by_start() -> None:
    s1 = _span(PIIType.EMAIL, 15, 25, "a@test.com")
    s2 = _span(PIIType.PHONE, 0, 14, "06 12 34 56 78")
    s3 = _span(PIIType.NIR, 30, 50, "185067505600132   ")

    service = DetectionService(detectors=[
        _mock_detector("d1", [s1, s3]),
        _mock_detector("d2", [s2]),
    ])

    result = await service.detect_all("texte fictif de test")

    starts = [s.start for s in result]
    assert starts == sorted(starts)


# ── Mode dégradé ──────────────────────────────────────────────────────────────

async def test_detect_all_failing_detector_does_not_stop_pipeline() -> None:
    """Un détecteur défaillant est ignoré ; les autres continuent."""
    span = _span(PIIType.EMAIL, 0, 10, "a@test.com")

    service = DetectionService(detectors=[
        _mock_detector("good", [span]),
        _failing_detector("bad"),
    ])

    result = await service.detect_all("a@test.com texte")

    assert result == [span]


async def test_detect_all_all_detectors_fail_returns_empty() -> None:
    service = DetectionService(detectors=[
        _failing_detector("bad1"),
        _failing_detector("bad2"),
    ])

    result = await service.detect_all("texte")

    assert result == []


async def test_detect_all_calls_all_detectors_in_parallel() -> None:
    """Vérifie que tous les détecteurs reçoivent le même contenu."""
    content = "alice@example.fr"
    d1 = _mock_detector("d1", [])
    d2 = _mock_detector("d2", [])

    await DetectionService(detectors=[d1, d2]).detect_all(content)

    d1.detect.assert_awaited_once_with(content)
    d2.detect.assert_awaited_once_with(content)
