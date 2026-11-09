"""Tests de la validation des Settings (clé JWT, algorithme)."""

import logging

import pytest
from pydantic import ValidationError

from anonymia.settings import _INSECURE_DEFAULT_KEY, Settings

_STRONG_KEY = "k" * 40


def test_short_secret_key_refuses_startup() -> None:
    with pytest.raises(ValidationError, match="SECRET_KEY trop courte"):
        Settings(secret_key="trop-courte")


def test_default_secret_key_only_warns(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="anonymia.settings"):
        settings = Settings(secret_key=_INSECURE_DEFAULT_KEY)
    assert settings.secret_key.get_secret_value() == _INSECURE_DEFAULT_KEY
    assert any("valeur par défaut" in r.getMessage() for r in caplog.records)


def test_compose_fallback_key_only_warns(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="anonymia.settings"):
        Settings(secret_key="changeme-not-for-production-32-bytes-min")
    assert any("valeur par défaut" in r.getMessage() for r in caplog.records)


def test_strong_secret_key_no_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="anonymia.settings"):
        Settings(secret_key=_STRONG_KEY)
    assert not caplog.records


def test_asymmetric_jwt_algorithm_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(secret_key=_STRONG_KEY, jwt_algorithm="RS256")  # type: ignore[arg-type]


def test_secure_defaults() -> None:
    settings = Settings(secret_key=_STRONG_KEY)
    assert settings.registration_open is False
    assert settings.expose_api_docs is False
    assert settings.rate_limit_enabled is True
    assert settings.access_token_expire_minutes <= 15
    assert settings.llm_max_retries <= 1
