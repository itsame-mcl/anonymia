import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout

from anonymia.persistence.database import bootstrap_admin, bootstrap_schema, create_pool
from anonymia.presentation.routes import admin, audit, auth, detection, preferences
from anonymia.settings import get_settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Cycle de vie de l'application : pool DB partagé + client LLM optionnel."""
    settings = get_settings()

    pool = create_pool(settings.database_url)
    try:
        await pool.open(wait=True, timeout=10)
    except PoolTimeout as exc:
        logger.critical(
            "Impossible de se connecter à la base de données (%s). "
            "Vérifiez que PostgreSQL est démarré et que DATABASE_URL est correcte.",
            settings.database_url,
        )
        raise RuntimeError("Base de données inaccessible au démarrage") from exc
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

    if settings.spacy_enabled:
        try:
            import spacy

            app.state.spacy_model = spacy.load("fr_core_news_lg")
            logger.info("Modèle spaCy fr_core_news_lg chargé.")
        except (ImportError, OSError) as exc:
            logger.warning(
                "spaCy indisponible (%s) — mode dégradé sans détecteur NER.", exc
            )
            app.state.spacy_model = None
    else:
        app.state.spacy_model = None

    try:
        if settings.bootstrap_db:
            async with pool.connection() as conn:
                await bootstrap_schema(conn)
            admin_user = settings.bootstrap_admin_username
            admin_pass = settings.bootstrap_admin_password.get_secret_value()
            if admin_user and admin_pass:
                async with pool.connection() as conn:
                    await bootstrap_admin(conn, admin_user, admin_pass)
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
    app.include_router(admin.router)
    app.include_router(preferences.router)
    return app


app = create_app()
