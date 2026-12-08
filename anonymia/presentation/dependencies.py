"""Composition root : assemble repositories, services, détecteurs et stratégies.

Avec le cycle de vie de `main.py` (objets partagés créés au démarrage), seul
module de la couche présentation autorisé à instancier des classes concrètes
d'infrastructure et de persistance. Les routes, elles, ne voient que des
services.
"""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from anonymia.infrastructure.detectors.llm_detector import LLMDetector
from anonymia.infrastructure.detectors.regex_detector import RegexDetector
from anonymia.infrastructure.detectors.spacy_detector import SpacyDetector
from anonymia.infrastructure.llm.anonymization_output_verifier import LLMAnonymizationVerifier
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.llm_injection_judge import LLMInjectionJudge
from anonymia.infrastructure.llm.output_verifier import OutputVerifier
from anonymia.infrastructure.strategies.llm_anonymization_strategy import (
    LLMAnonymizationStrategy,
)
from anonymia.infrastructure.strategies.masking_strategy import MaskingStrategy
from anonymia.infrastructure.strategies.pseudonymization_strategy import (
    PseudonymizationStrategy,
)
from anonymia.observability import current_user_var
from anonymia.persistence.database import Connection
from anonymia.persistence.postgres_app_settings_repository import (
    PostgresAppSettingsRepository,
)
from anonymia.persistence.postgres_audit_repository import PostgresAuditRepository
from anonymia.persistence.postgres_user_preferences_repository import (
    PostgresUserPreferencesRepository,
)
from anonymia.persistence.postgres_user_repository import PostgresUserRepository
from anonymia.presentation.rate_limit import RateLimitTicket
from anonymia.service.anonymization_service import AnonymizationService
from anonymia.service.app_settings_service import AppSettingsService
from anonymia.service.audit_service import AuditService
from anonymia.service.auth_service import AuthService, decode_token
from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.user import CurrentUser, UserRole
from anonymia.service.exceptions import AuthenticationError
from anonymia.service.interfaces.anonymization_strategy import AnonymizationStrategy
from anonymia.service.interfaces.llm_client import LLMClient
from anonymia.service.interfaces.pii_detector import PIIDetector
from anonymia.service.preferences_service import PreferencesService
from anonymia.service.user_service import UserService
from anonymia.settings import Settings, get_settings

_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")

# ── Services adossés à la BDD ────────────────────────────────────────────────


async def get_db_conn(request: Request) -> AsyncGenerator[Connection, None]:
    """Une connexion du pool par requête, validée (commit) à la sortie."""
    async with request.app.state.pool.connection() as conn:
        yield conn


DbConn = Annotated[Connection, Depends(get_db_conn)]


def get_auth_service(
    conn: DbConn, settings: Annotated[Settings, Depends(get_settings)]
) -> AuthService:
    return AuthService(
        repo=PostgresUserRepository(conn),
        secret_key=settings.secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
        token_expire_minutes=settings.access_token_expire_minutes,
    )


def get_user_service(conn: DbConn) -> UserService:
    return UserService(repo=PostgresUserRepository(conn))


def get_preferences_service(conn: DbConn) -> PreferencesService:
    return PreferencesService(repo=PostgresUserPreferencesRepository(conn))


def get_audit_service(conn: DbConn) -> AuditService:
    return AuditService(repo=PostgresAuditRepository(conn))


def get_app_settings_service(
    conn: DbConn, settings: Annotated[Settings, Depends(get_settings)]
) -> AppSettingsService:
    return AppSettingsService(
        repo=PostgresAppSettingsRepository(conn),
        default_registration_open=settings.registration_open,
    )


# ── Détection et anonymisation ───────────────────────────────────────────────


def get_llm_client(request: Request) -> LLMClient | None:
    """Retourne le client LLM créé au démarrage, ou None (mode dégradé)."""
    return getattr(request.app.state, "llm_client", None)


def get_detection_service(
    request: Request,
    llm_client: Annotated[LLMClient | None, Depends(get_llm_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DetectionService:
    """Assemble les détecteurs disponibles : regex toujours, LLM et spaCy si configurés."""
    detectors: list[PIIDetector] = [RegexDetector()]
    if llm_client is not None:
        detectors.append(
            LLMDetector(
                client=llm_client,
                injection_filter=InjectionFilter(),
                output_verifier=OutputVerifier(),
                judge=LLMInjectionJudge(client=llm_client),
                judge_threshold=settings.injection_judge_threshold,
            )
        )
    spacy_model = getattr(request.app.state, "spacy_model", None)
    if spacy_model is not None:
        detectors.append(SpacyDetector(nlp=spacy_model))
    return DetectionService(detectors=detectors)


def get_anonymization_service(
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
    conn: DbConn,
) -> AnonymizationService:
    return AnonymizationService(
        detection_service=detection_service,
        audit_repository=PostgresAuditRepository(conn),
    )


def select_strategy(name: str, llm_client: LLMClient | None = None) -> AnonymizationStrategy:
    """Résout le nom de stratégie en instance, en injectant le LLM si requis.

    Appelée par les routes (le nom vient du corps de la requête, déjà validé
    par le schéma Pydantic) ; vit ici car elle instancie des classes concrètes.
    """
    match name:
        case "masking":
            return MaskingStrategy()
        case "pseudonymization":
            return PseudonymizationStrategy()
        case "llm_direct" if llm_client is not None:
            return LLMAnonymizationStrategy(
                client=llm_client,
                injection_filter=InjectionFilter(),
                output_verifier=LLMAnonymizationVerifier(),
            )
        case "llm_direct":
            detail = "La stratégie 'llm_direct' requiert un LLM configuré (LLM_ENABLED=true)."
        case _:
            detail = f"Stratégie inconnue : {name!r}."
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


# ── Authentification et rôles ────────────────────────────────────────────────


def _unauthorized(exc: AuthenticationError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=str(exc),
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    token: Annotated[str, Depends(_oauth2_scheme)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CurrentUser:
    """Décode le token JWT et retourne l'identité de l'utilisateur.

    N'ouvre pas de connexion BDD — decode_token est une opération sans état.
    Suffit pour les routes bon marché (/auth/me, préférences) ; les routes
    coûteuses ou sensibles passent par get_verified_user.
    """
    try:
        user = decode_token(
            token,
            secret_key=settings.secret_key.get_secret_value(),
            algorithm=settings.jwt_algorithm,
        )
    except AuthenticationError as exc:
        raise _unauthorized(exc) from exc
    # Attribution des logs (dont la consommation LLM) à l'utilisateur courant.
    current_user_var.set(user.username)
    return user


async def get_verified_user(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> CurrentUser:
    """Identité du token confrontée à la BDD : compte actif, rôle à jour.

    Un aller-retour BDD par appel, réservé aux routes où une révocation doit
    être immédiate : traitement de documents (coût LLM) et administration.
    Un compte désactivé ou supprimé est rejeté même si son token est encore
    valide ; un rôle rétrogradé est appliqué sans attendre l'expiration.
    """
    try:
        return await auth_service.verify_account(current_user.user_id)
    except AuthenticationError as exc:
        raise _unauthorized(exc) from exc


async def require_supervisor(
    current_user: Annotated[CurrentUser, Depends(get_verified_user)],
) -> CurrentUser:
    """Vérifie que l'utilisateur a le rôle supervisor ou admin. Lève 403 sinon."""
    if current_user.role not in (UserRole.SUPERVISOR, UserRole.ADMIN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès réservé aux superviseurs.",
        )
    return current_user


async def require_admin(
    current_user: Annotated[CurrentUser, Depends(get_verified_user)],
) -> CurrentUser:
    """Vérifie que l'utilisateur a le rôle admin. Lève 403 sinon."""
    if current_user.role is not UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès réservé aux administrateurs.",
        )
    return current_user


# ── Limitation de débit ──────────────────────────────────────────────────────

_WINDOW_SECONDS: float = 60.0


def _check_rate_limit(
    request: Request, settings: Settings, *, key: str, limit: int
) -> RateLimitTicket:
    """Compte la requête pour `key` ; lève 429 si la limite par minute est atteinte."""
    if not settings.rate_limit_enabled:
        return RateLimitTicket(limiter=None, key=key)
    limiter = request.app.state.rate_limiter
    retry_after = limiter.check(key, limit=limit, window_seconds=_WINDOW_SECONDS)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop de requêtes : réessayez plus tard.",
            headers={"Retry-After": str(max(1, round(retry_after)))},
        )
    return RateLimitTicket(
        limiter=limiter, key=key, injection_penalty=settings.rate_limit_injection_penalty
    )


def rate_limit_auth(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> RateLimitTicket:
    """Limite les routes d'authentification par adresse IP (anti-force brute)."""
    client_ip = request.client.host if request.client is not None else "unknown"
    return _check_rate_limit(
        request, settings, key=f"auth:{client_ip}", limit=settings.rate_limit_auth_per_minute
    )


def rate_limit_processing(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(get_verified_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RateLimitTicket:
    """Limite les routes de traitement par utilisateur (protection du quota LLM).

    Le ticket retourné permet à la route d'appliquer une pénalité si la
    requête s'avère adversariale (injection détectée).
    """
    return _check_rate_limit(
        request,
        settings,
        key=f"user:{current_user.user_id}",
        limit=settings.rate_limit_processing_per_minute,
    )
