"""Tests de l'ouverture du pool (sans base : unitaires)."""

import pytest

from anonymia.persistence.database import open_pool
from anonymia.service.exceptions import PersistenceError


async def test_open_pool_raises_persistence_error_when_database_is_unreachable() -> None:
    """Une base injoignable devient une erreur métier, sans la DSN dans le message."""
    dsn = "postgresql://anonymia:motdepasse-secret@127.0.0.1:1/anonymia?connect_timeout=1"
    with pytest.raises(PersistenceError) as exc_info:
        await open_pool(dsn, timeout=0.5)
    assert "motdepasse-secret" not in str(exc_info.value)
