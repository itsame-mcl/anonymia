"""Service d'authentification (F1).

Exception assumée à la règle « pas de bibliothèque externe dans service/ » :
bcrypt et PyJWT sont des primitives cryptographiques pures (sans I/O ni état),
les isoler derrière un port n'apporterait ni testabilité ni mode dégradé.
La règle vise les dépendances d'infrastructure (psycopg, openai, spaCy…).
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import bcrypt
import jwt

from anonymia.service.entities.user import CurrentUser, User, UserRole
from anonymia.service.exceptions import AuthenticationError, PersistenceError
from anonymia.service.interfaces.user_repository import UserRepository


def _hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


# Hash factice comparé quand le compte n'existe pas. Sans lui, la réponse
# « compte inconnu » serait ~100 ms plus rapide que « mot de passe erroné »
# (bcrypt sauté), ce qui permettrait d'énumérer les comptes existants par
# chronométrage — le message d'erreur générique ne suffit pas.
_DUMMY_HASH = _hash_password("dummy-password-egalisation-timing")


def decode_token(token: str, *, secret_key: str, algorithm: str) -> CurrentUser:
    """Décode un JWT Bearer et retourne l'identité de l'utilisateur.

    Opération sans état — n'accède pas à la BDD.
    Lève AuthenticationError si le token est invalide ou expiré.
    """
    try:
        payload: dict[str, Any] = jwt.decode(token, secret_key, algorithms=[algorithm])
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Token invalide ou expiré.") from exc

    username = payload.get("sub")
    uid_str = payload.get("uid")
    role_str = payload.get("role")
    if (
        not isinstance(username, str)
        or not isinstance(uid_str, str)
        or not isinstance(role_str, str)
    ):
        raise AuthenticationError("Token invalide : claims manquants.")

    try:
        return CurrentUser(user_id=UUID(uid_str), username=username, role=UserRole(role_str))
    except ValueError as exc:
        raise AuthenticationError("Token invalide : claims malformés.") from exc


class AuthService:
    """Gère l'inscription, l'authentification et la validation des tokens JWT."""

    def __init__(
        self,
        repo: UserRepository,
        secret_key: str,
        algorithm: str,
        token_expire_minutes: int,
    ) -> None:
        self._repo = repo
        self._secret_key = secret_key
        self._algorithm = algorithm
        self._token_expire_minutes = token_expire_minutes

    async def register(self, username: str, password: str) -> User:
        """Crée un compte utilisateur public avec le rôle USER."""
        return await self.create_user(username, password, UserRole.USER)

    async def create_user(self, username: str, password: str, role: UserRole) -> User:
        """Crée un compte avec le rôle spécifié (usage admin).

        Lève AuthenticationError si le nom d'utilisateur est déjà pris.
        """
        password_hash = _hash_password(password)
        try:
            return await self._repo.create(username, password_hash, role)
        except PersistenceError as exc:
            raise AuthenticationError(str(exc)) from exc

    async def login(self, username: str, password: str) -> str:
        """Vérifie les identifiants et retourne un token JWT Bearer.

        Lève AuthenticationError si les identifiants sont incorrects.

        Deux requêtes distinctes (hash puis profil) : choix de lisibilité
        assumé — chaque méthode du port a une responsabilité unique, et le
        surcoût d'un aller-retour BDD est négligeable sur un login.
        """
        stored_hash = await self._repo.get_password_hash(username)
        if stored_hash is None:
            # Compte inconnu : on paie quand même le coût d'un bcrypt pour
            # égaliser le temps de réponse (anti-énumération par timing).
            _verify_password(password, _DUMMY_HASH)
            raise AuthenticationError("Identifiants incorrects.")
        if not _verify_password(password, stored_hash):
            # Message volontairement générique pour ne pas divulguer si le
            # compte existe.
            raise AuthenticationError("Identifiants incorrects.")

        user = await self._repo.find_by_username(username)
        if user is None or not user.is_active:
            raise AuthenticationError("Identifiants incorrects.")
        return self._encode_token(user)

    def decode_token(self, token: str) -> CurrentUser:
        return decode_token(token, secret_key=self._secret_key, algorithm=self._algorithm)

    def _encode_token(self, user: User) -> str:
        expire = datetime.now(UTC) + timedelta(minutes=self._token_expire_minutes)
        payload: dict[str, Any] = {
            "sub": user.username,
            "uid": str(user.id),
            "role": str(user.role),
            "exp": expire,
        }
        return jwt.encode(payload, self._secret_key, algorithm=self._algorithm)
