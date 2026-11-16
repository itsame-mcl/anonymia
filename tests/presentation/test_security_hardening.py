"""Tests transverses : en-têtes de sécurité, documentation, utilisateur vérifié."""

import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from anonymia.presentation.dependencies import (
    get_audit_service,
    get_auth_service,
    get_current_user,
    get_detection_service,
)
from anonymia.presentation.main import create_app
from anonymia.service.auth_service import AuthService
from anonymia.service.entities.detection_result import DetectionResult
from anonymia.service.entities.user import CurrentUser, User, UserRole
from anonymia.settings import Settings, get_settings

_KEY = "test-secret-key-32-bytes-minimum-ok"


async def test_responses_are_never_cached() -> None:
    app = create_app(lifespan=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        resp = await ac.get("/health")
    assert resp.headers["Cache-Control"] == "no-store"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"


async def test_api_docs_hidden_by_default() -> None:
    app = create_app(lifespan=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        assert (await ac.get("/docs")).status_code == 404
        assert (await ac.get("/openapi.json")).status_code == 404


async def test_api_docs_exposed_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXPOSE_API_DOCS", "true")
    get_settings.cache_clear()
    app = create_app(lifespan=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        assert (await ac.get("/openapi.json")).status_code == 200


# ── get_verified_user : révocation immédiate ──────────────────────────────────


def _db_user(user_id: uuid.UUID, role: UserRole, is_active: bool) -> User:
    return User(
        id=user_id,
        username="alice",
        role=role,
        created_at=datetime.now(UTC),
        is_active=is_active,
    )


def _app_with_db_user(token_user: CurrentUser, db_user: User | None):  # type: ignore[no-untyped-def]
    app = create_app(lifespan=False)
    app.dependency_overrides[get_settings] = lambda: Settings(secret_key=_KEY)
    app.dependency_overrides[get_current_user] = lambda: token_user
    repo = AsyncMock()
    repo.find_by_id.return_value = db_user
    app.dependency_overrides[get_auth_service] = lambda: AuthService(
        repo=repo, secret_key=_KEY, algorithm="HS256", token_expire_minutes=15
    )
    detection = AsyncMock()
    detection.detect_all.return_value = DetectionResult()
    app.dependency_overrides[get_detection_service] = lambda: detection
    return app


async def test_deactivated_account_rejected_despite_valid_token() -> None:
    uid = uuid.uuid4()
    token_user = CurrentUser(user_id=uid, username="alice", role=UserRole.USER)
    app = _app_with_db_user(token_user, _db_user(uid, UserRole.USER, is_active=False))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        resp = await ac.post("/detect", json={"content": "texte"})
    assert resp.status_code == 401


async def test_deleted_account_rejected_despite_valid_token() -> None:
    uid = uuid.uuid4()
    token_user = CurrentUser(user_id=uid, username="alice", role=UserRole.ADMIN)
    app = _app_with_db_user(token_user, None)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        resp = await ac.get("/admin/users")
    assert resp.status_code == 401


async def test_demoted_role_applied_immediately() -> None:
    """Le token dit « admin », la BDD dit « user » : l'accès admin est refusé."""
    uid = uuid.uuid4()
    token_user = CurrentUser(user_id=uid, username="alice", role=UserRole.ADMIN)
    app = _app_with_db_user(token_user, _db_user(uid, UserRole.USER, is_active=True))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        resp = await ac.get("/admin/users")
    assert resp.status_code == 403


async def test_promoted_role_applied_immediately() -> None:
    """Le token dit « user », la BDD dit « supervisor » : l'audit est accessible."""
    uid = uuid.uuid4()
    token_user = CurrentUser(user_id=uid, username="alice", role=UserRole.USER)
    app = _app_with_db_user(token_user, _db_user(uid, UserRole.SUPERVISOR, is_active=True))
    audit = AsyncMock()
    audit.find_entries.return_value = []
    app.dependency_overrides[get_audit_service] = lambda: audit
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        resp = await ac.get("/audit")
    assert resp.status_code == 200


async def test_active_account_passes() -> None:
    uid = uuid.uuid4()
    token_user = CurrentUser(user_id=uid, username="alice", role=UserRole.USER)
    app = _app_with_db_user(token_user, _db_user(uid, UserRole.USER, is_active=True))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as ac:
        resp = await ac.post("/detect", json={"content": "texte"})
    assert resp.status_code == 200
