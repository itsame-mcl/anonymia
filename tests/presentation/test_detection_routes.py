"""Tests des routes /detect et /anonymize.

Utilise httpx.AsyncClient avec dependency_overrides pour court-circuiter la
BDD et les détecteurs réels. Les services sont remplacés par des fakes simples.
"""

import uuid
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from anonymia.presentation.dependencies import (
    get_anonymization_service,
    get_current_user,
    get_db_conn,
    get_detection_service,
    get_verified_user,
)
from anonymia.presentation.main import create_app
from anonymia.service.entities.detection_result import DetectionResult
from anonymia.service.entities.document import AnonymizedDocument
from anonymia.service.entities.pii import PIISpan, PIIType
from anonymia.service.entities.user import CurrentUser, UserRole


def _span(pii_type: PIIType, start: int, end: int, text: str) -> PIISpan:
    return PIISpan(
        type=pii_type,
        start=start,
        end=end,
        text=text,
        confidence=0.99,
        detector_name="regex",
    )


def _fake_current_user() -> CurrentUser:
    return CurrentUser(user_id=uuid.uuid4(), username="alice", role=UserRole.USER)


async def _fake_db_conn() -> AsyncGenerator[AsyncMock, None]:
    yield AsyncMock()


@pytest.fixture
def test_app():  # type: ignore[no-untyped-def]
    app = create_app(lifespan=False)
    app.dependency_overrides[get_current_user] = _fake_current_user
    app.dependency_overrides[get_verified_user] = _fake_current_user
    app.dependency_overrides[get_db_conn] = _fake_db_conn
    return app


@pytest.fixture
async def client(test_app) -> AsyncClient:  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
        yield ac


# ── POST /detect ──────────────────────────────────────────────────────────────


async def test_detect_returns_spans(test_app, client: AsyncClient) -> None:
    email_span = _span(PIIType.EMAIL, 7, 22, "alice@example.fr")

    fake_detection = AsyncMock()
    fake_detection.detect_all.return_value = DetectionResult(spans=(email_span,))
    test_app.dependency_overrides[get_detection_service] = lambda: fake_detection

    response = await client.post("/detect", json={"content": "Email: alice@example.fr"})

    assert response.status_code == 200
    spans = response.json()["spans"]
    assert len(spans) == 1
    assert spans[0]["type"] == "EMAIL"
    assert spans[0]["text"] == "alice@example.fr"


async def test_detect_no_pii_returns_empty_list(test_app, client: AsyncClient) -> None:
    fake_detection = AsyncMock()
    fake_detection.detect_all.return_value = DetectionResult(spans=())
    test_app.dependency_overrides[get_detection_service] = lambda: fake_detection

    response = await client.post("/detect", json={"content": "Texte sans données personnelles."})

    assert response.status_code == 200
    assert response.json()["spans"] == []


async def test_detect_empty_content_returns_422(client: AsyncClient) -> None:
    response = await client.post("/detect", json={"content": "   "})
    assert response.status_code == 422


async def test_detect_requires_auth() -> None:
    app = create_app(lifespan=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post("/detect", json={"content": "texte"})
    assert response.status_code == 401


# ── POST /anonymize ───────────────────────────────────────────────────────────


async def test_anonymize_returns_document(test_app, client: AsyncClient) -> None:
    doc = AnonymizedDocument(
        source_id="abc123",
        content="Email: [EMAIL_1]",
        strategy="masking",
        pii_count={PIIType.EMAIL: 1},
    )
    fake_anon = AsyncMock()
    fake_anon.anonymize.return_value = doc
    test_app.dependency_overrides[get_anonymization_service] = lambda: fake_anon

    response = await client.post("/anonymize", json={"content": "Email: alice@example.fr"})

    assert response.status_code == 200
    data = response.json()
    assert data["content"] == "Email: [EMAIL_1]"
    assert data["strategy"] == "masking"
    assert data["pii_count"]["EMAIL"] == 1


async def test_anonymize_no_pii(test_app, client: AsyncClient) -> None:
    content = "Texte sans données personnelles."
    doc = AnonymizedDocument(
        source_id="deadbeef",
        content=content,
        strategy="masking",
    )
    fake_anon = AsyncMock()
    fake_anon.anonymize.return_value = doc
    test_app.dependency_overrides[get_anonymization_service] = lambda: fake_anon

    response = await client.post("/anonymize", json={"content": content})

    assert response.status_code == 200
    assert response.json()["content"] == content
    assert response.json()["pii_count"] == {}


async def test_anonymize_empty_content_returns_422(client: AsyncClient) -> None:
    response = await client.post("/anonymize", json={"content": ""})
    assert response.status_code == 422


async def test_anonymize_requires_auth() -> None:
    app = create_app(lifespan=False)
    app.dependency_overrides[get_db_conn] = _fake_db_conn
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.post("/anonymize", json={"content": "texte"})
    assert response.status_code == 401


# ── Borne de taille du contenu (C3) ──────────────────────────────────────────


async def test_detect_content_over_limit_returns_422(client: AsyncClient) -> None:
    from anonymia.presentation.schemas.detection import MAX_CONTENT_CHARS

    response = await client.post("/detect", json={"content": "a" * (MAX_CONTENT_CHARS + 1)})
    assert response.status_code == 422


async def test_anonymize_content_over_limit_returns_422(client: AsyncClient) -> None:
    from anonymia.presentation.schemas.detection import MAX_CONTENT_CHARS

    response = await client.post("/anonymize", json={"content": "a" * (MAX_CONTENT_CHARS + 1)})
    assert response.status_code == 422
