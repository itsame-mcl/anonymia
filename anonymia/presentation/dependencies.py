from collections.abc import AsyncGenerator
from typing import Annotated

import psycopg
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from anonymia.infrastructure.detectors.llm_detector import LLMDetector
from anonymia.infrastructure.detectors.regex_detector import RegexDetector
from anonymia.infrastructure.detectors.spacy_detector import SpacyDetector
from anonymia.infrastructure.llm.injection_filter import InjectionFilter
from anonymia.infrastructure.llm.llm_injection_judge import LLMInjectionJudge
from anonymia.infrastructure.llm.output_verifier import OutputVerifier
from anonymia.persistence.postgres_audit_repository import PostgresAuditRepository
from anonymia.persistence.postgres_user_preferences_repository import (
    PostgresUserPreferencesRepository,
)
from anonymia.persistence.postgres_user_repository import PostgresUserRepository
from anonymia.service.anonymization_service import AnonymizationService
from anonymia.service.audit_service import AuditService
from anonymia.service.auth_service import AuthService, decode_token
from anonymia.service.detection_service import DetectionService
from anonymia.service.entities.user import CurrentUser, UserRole
from anonymia.service.exceptions import AuthenticationError
from anonymia.service.interfaces.pii_detector import PIIDetector
from anonymia.settings import Settings, get_settings

_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")


async def get_db_conn(
    request: Request,
) -> AsyncGenerator[psycopg.AsyncConnection, None]:  # type: ignore[type-arg]
    async with request.app.state.pool.connection() as conn:
        yield conn


def get_user_repository(
    conn: Annotated[psycopg.AsyncConnection, Depends(get_db_conn)],  # type: ignore[type-arg]
) -> PostgresUserRepository:
    return PostgresUserRepository(conn)


def get_audit_repository(
    conn: Annotated[psycopg.AsyncConnection, Depends(get_db_conn)],  # type: ignore[type-arg]
) -> PostgresAuditRepository:
    return PostgresAuditRepository(conn)


def get_preferences_repository(
    conn: Annotated[psycopg.AsyncConnection, Depends(get_db_conn)],  # type: ignore[type-arg]
) -> PostgresUserPreferencesRepository:
    return PostgresUserPreferencesRepository(conn)


def get_auth_service(
    repo: Annotated[PostgresUserRepository, Depends(get_user_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthService:
    return AuthService(
        repo=repo,
        secret_key=settings.secret_key,
        algorithm=settings.jwt_algorithm,
        token_expire_minutes=settings.access_token_expire_minutes,
    )


def get_detection_service(request: Request) -> DetectionService:
    detectors: list[PIIDetector] = [RegexDetector()]
    llm_client = getattr(request.app.state, "llm_client", None)
    if llm_client is not None:
        detectors.append(
            LLMDetector(
                client=llm_client,
                injection_filter=InjectionFilter(),
                output_verifier=OutputVerifier(),
                judge=LLMInjectionJudge(client=llm_client),
            )
        )
    spacy_model = getattr(request.app.state, "spacy_model", None)
    if spacy_model is not None:
        detectors.append(SpacyDetector(nlp=spacy_model))
    return DetectionService(detectors=detectors)


def get_llm_client(request: Request) -> object:
    """Retourne le client LLM configuré au démarrage, ou None."""
    return getattr(request.app.state, "llm_client", None)


def get_anonymization_service(
    detection_service: Annotated[DetectionService, Depends(get_detection_service)],
    audit_repository: Annotated[PostgresAuditRepository, Depends(get_audit_repository)],
) -> AnonymizationService:
    return AnonymizationService(
        detection_service=detection_service,
        audit_repository=audit_repository,
    )


def get_audit_service(
    audit_repository: Annotated[PostgresAuditRepository, Depends(get_audit_repository)],
) -> AuditService:
    return AuditService(repo=audit_repository)


async def get_current_user(
    token: Annotated[str, Depends(_oauth2_scheme)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CurrentUser:
    """Décode le token JWT et retourne l'identité de l'utilisateur.

    N'ouvre pas de connexion BDD — decode_token est une opération sans état.
    """
    try:
        return decode_token(
            token,
            secret_key=settings.secret_key,
            algorithm=settings.jwt_algorithm,
        )
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


async def require_supervisor(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """Vérifie que l'utilisateur a le rôle supervisor ou admin. Lève 403 sinon."""
    if current_user.role not in (UserRole.SUPERVISOR, UserRole.ADMIN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès réservé aux superviseurs.",
        )
    return current_user


async def require_admin(
    current_user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    """Vérifie que l'utilisateur a le rôle admin. Lève 403 sinon."""
    if current_user.role is not UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès réservé aux administrateurs.",
        )
    return current_user
