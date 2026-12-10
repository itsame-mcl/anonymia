import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from anonymia.infrastructure.detectors.spacy_detector import load_spacy_model
from anonymia.infrastructure.llm.llm_provider_client import LLMProviderClient
from anonymia.observability import configure_logging
from anonymia.persistence.database import bootstrap_admin, bootstrap_schema, open_pool
from anonymia.presentation.rate_limit import SlidingWindowRateLimiter
from anonymia.presentation.routes import admin, audit, auth, detection, preferences
from anonymia.service.exceptions import PersistenceError
from anonymia.service.passwords import hash_password
from anonymia.settings import get_settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Cycle de vie : pool BDD partagé, client LLM et modèle spaCy optionnels."""
    settings = get_settings()

    try:
        pool = await open_pool(settings.database_url)
    except PersistenceError:
        logger.critical(
            "Impossible de se connecter à la base de données. "
            "Vérifiez que PostgreSQL est démarré et que DATABASE_URL est correcte."
        )
        raise
    app.state.pool = pool

    app.state.llm_client = (
        LLMProviderClient(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            max_output_tokens=settings.llm_max_output_tokens,
        )
        if settings.llm_enabled
        else None
    )
    # Modèle chargé une fois (~550 Mo) ; None = mode dégradé sans détecteur NER.
    app.state.spacy_model = load_spacy_model() if settings.spacy_enabled else None

    try:
        if settings.bootstrap_db:
            async with pool.connection() as conn:
                await bootstrap_schema(conn)
                admin_user = settings.bootstrap_admin_username
                admin_pass = settings.bootstrap_admin_password.get_secret_value()
                if admin_user and admin_pass:
                    await bootstrap_admin(conn, admin_user, await hash_password(admin_pass))
        yield
    finally:
        if app.state.llm_client is not None:
            await app.state.llm_client.aclose()
        await pool.close()


def create_app(*, lifespan: bool = True) -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="Anonymia",
        description="API de caviardage automatique de documents administratifs.",
        version="0.1.0",
        lifespan=_lifespan if lifespan else None,
        # Documentation interactive désactivée hors développement (EXPOSE_API_DOCS).
        docs_url="/docs" if settings.expose_api_docs else None,
        redoc_url="/redoc" if settings.expose_api_docs else None,
        openapi_url="/openapi.json" if settings.expose_api_docs else None,
    )
    # Limiteur de débit en mémoire, partagé par toutes les requêtes du processus.
    app.state.rate_limiter = SlidingWindowRateLimiter()

    @app.middleware("http")
    async def _security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        """Les réponses contiennent des documents : jamais de mise en cache."""
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(PersistenceError)
    async def _persistence_error(request: Request, exc: PersistenceError) -> JSONResponse:
        """Réponse fixe : le détail d'une erreur de persistance ne sort pas de l'API."""
        logger.error("persistence_error", extra={"path": request.url.path, "error": str(exc)})
        return JSONResponse(status_code=500, content={"detail": "Erreur interne de persistance."})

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
