"""Service d'authentification (F1) : connexion et tokens JWT.

PyJWT est importé directement : primitive cryptographique pure, sans I/O
(même exception assumée que bcrypt, voir passwords.py).
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt

from anonymia.service.entities.user import CurrentUser, User, UserRole
from anonymia.service.exceptions import AuthenticationError
from anonymia.service.interfaces.user_repository import UserRepository
from anonymia.service.passwords import DUMMY_HASH, MAX_PASSWORD_BYTES, verify_password

# Message volontairement unique : ne révèle pas si c'est le compte ou le mot
# de passe qui est en cause.
_BAD_CREDENTIALS = "Identifiants incorrects."


def decode_token(token: str, *, secret_key: str, algorithm: str) -> CurrentUser:
    """Décode un JWT Bearer et retourne l'identité de l'utilisateur.

    Fonction sans état, hors d'AuthService : elle n'a pas besoin de la BDD,
    ce qui permet aux routes bon marché de s'authentifier sans connexion.
    Lève AuthenticationError si le token est invalide ou expiré.
    """
    try:
        payload: dict[str, Any] = jwt.decode(token, secret_key, algorithms=[algorithm])
        return CurrentUser(
            user_id=UUID(payload["uid"]),
            username=str(payload["sub"]),
            role=UserRole(payload["role"]),
        )
    except jwt.PyJWTError as exc:
        raise AuthenticationError("Token invalide ou expiré.") from exc
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise AuthenticationError("Token invalide : claims manquants ou malformés.") from exc


class AuthService:
    """Vérifie les identifiants, émet les tokens JWT et revalide les comptes."""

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

    async def login(self, username: str, password: str) -> str:
        """Vérifie les identifiants et retourne un token JWT Bearer.

        Lève AuthenticationError si les identifiants sont incorrects.

        Deux requêtes distinctes (hash puis profil) : choix de lisibilité
        assumé — chaque méthode du port a une responsabilité unique, et le
        surcoût d'un aller-retour BDD est négligeable sur un login.
        """
        if len(password.encode()) > MAX_PASSWORD_BYTES:
            # Aucun hash stocké ne peut correspondre : inutile (et impossible
            # avec bcrypt >= 5) de le vérifier.
            raise AuthenticationError(_BAD_CREDENTIALS)

        stored_hash = await self._repo.get_password_hash(username)
        # Compte inconnu : on paie quand même le coût d'un bcrypt, contre un
        # hash factice, pour égaliser le temps de réponse (anti-énumération).
        password_ok = await verify_password(password, stored_hash or DUMMY_HASH)
        if stored_hash is None or not password_ok:
            raise AuthenticationError(_BAD_CREDENTIALS)

        user = await self._repo.find_by_username(username)
        if user is None or not user.is_active:
            raise AuthenticationError(_BAD_CREDENTIALS)
        return self._encode_token(user)

    async def verify_account(self, user_id: UUID) -> CurrentUser:
        """Relit le compte en BDD : il doit exister et être actif.

        Retourne l'identité à jour (le rôle peut avoir changé depuis l'émission
        du token). Lève AuthenticationError sinon.
        """
        user = await self._repo.find_by_id(user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Compte inactif ou inexistant.")
        return CurrentUser(user_id=user.id, username=user.username, role=user.role)

    def _encode_token(self, user: User) -> str:
        expire = datetime.now(UTC) + timedelta(minutes=self._token_expire_minutes)
        payload: dict[str, Any] = {
            "sub": user.username,
            "uid": str(user.id),
            "role": str(user.role),
            "exp": expire,
        }
        return jwt.encode(payload, self._secret_key, algorithm=self._algorithm)
