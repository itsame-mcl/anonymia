import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout

from anonymia.observability import configure_logging
from anonymia.persistence.database import bootstrap_admin, bootstrap_schema, create_pool
from anonymia.presentation.rate_limit import SlidingWindowRateLimiter
from anonymia.presentation.routes import admin, audit, auth, detection, preferences
from anonymia.settings import get_settings

logger = logging.getLogger(__name__)


def _redact_dsn(dsn: str) -> str:
    """Masque le mot de passe d'une URL de connexion avant journalisation."""
    try:
        parts = urlsplit(dsn)
    except ValueError:
        return "<dsn illisible>"
    if parts.password is None:
        return dsn
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    netloc = f"{parts.username}:***@{host}" if parts.username else f"***@{host}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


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
            _redact_dsn(settings.database_url),
        )
        raise RuntimeError("Base de données inaccessible au démarrage") from exc
    app.state.pool = pool

    if settings.llm_enabled:
        from anonymia.infrastructure.llm.llm_provider_client import LLMProviderClient

        app.state.llm_client = LLMProviderClient(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            model=settings.llm_model,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
            max_output_tokens=settings.llm_max_output_tokens,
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
