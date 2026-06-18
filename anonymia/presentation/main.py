from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from anonymia.persistence.database import bootstrap_schema, create_pool
from anonymia.presentation.routes import audit, auth, detection
from anonymia.settings import get_settings


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Cycle de vie de l'application : pool DB partagé + client LLM optionnel."""
    settings = get_settings()

    pool = create_pool(settings.database_url)
    await pool.open()
    app.state.pool = pool

    if settings.llm_enabled:
        from anonymia.infrastructure.llm.sspcloud_client import SSPCloudClient

        app.state.llm_client = SSPCloudClient(
            base_url=settings.llm_base_url,
            api_key=settings.sspcloud_api_key.get_secret_value(),
            model=settings.llm_model,
        )
    else:
        app.state.llm_client = None

    try:
        if settings.bootstrap_db:
            async with pool.connection() as conn:
                await bootstrap_schema(conn)
        yield
    finally:
        await pool.close()


def create_app(*, lifespan: bool = True) -> FastAPI:
    app = FastAPI(
        title="Anonymia",
        description="API de caviardage automatique de documents administratifs.",
        version="0.1.0",
        lifespan=_lifespan if lifespan else None,
    )

    @app.get("/health", include_in_schema=False)
    async def health() -> JSONResponse:
        return JSONResponse({"status": "ok"})

    app.include_router(auth.router)
    app.include_router(detection.router)
    app.include_router(audit.router)
    return app


app = create_app()
