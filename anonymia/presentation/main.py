from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from anonymia.presentation.routes import audit, auth, detection
from anonymia.settings import get_settings


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Bootstrap du schéma Postgres au démarrage (si bootstrap_db=True)."""
    settings = get_settings()
    if settings.bootstrap_db:
        import psycopg

        from anonymia.persistence.database import bootstrap_schema

        async with await psycopg.AsyncConnection.connect(settings.database_url) as conn:
            await bootstrap_schema(conn)
    yield


def create_app(*, lifespan: bool = True) -> FastAPI:
    app = FastAPI(
        title="Anonymia",
        description="API de caviardage automatique de documents administratifs.",
        version="0.1.0",
        lifespan=_lifespan if lifespan else None,
    )
    app.include_router(auth.router)
    app.include_router(detection.router)
    app.include_router(audit.router)
    return app


app = create_app()
