"""Gestion des comptes utilisateurs : création, consultation, modification, suppression."""

from uuid import UUID

from anonymia.service.entities.user import User, UserRole
from anonymia.service.exceptions import SelfModificationError, UserNotFoundError
from anonymia.service.interfaces.user_repository import UserRepository
from anonymia.service.passwords import check_password_policy, hash_password

_NOT_FOUND = "Utilisateur introuvable."


class UserService:
    def __init__(self, repo: UserRepository) -> None:
        self._repo = repo

    async def create_user(
        self, username: str, password: str, role: UserRole = UserRole.USER
    ) -> User:
        """Crée un compte (rôle USER par défaut : c'est celui de l'inscription publique).

        Lève InvalidPasswordError si le mot de passe est hors bornes,
        UserAlreadyExistsError si le nom d'utilisateur est déjà pris.
        """
        check_password_policy(password)
        return await self._repo.create(username, await hash_password(password), role)

    async def list_users(self) -> list[User]:
        return await self._repo.find_all()

    async def update_user(
        self,
        user_id: UUID,
        *,
        acting_admin_id: UUID,
        role: UserRole | None = None,
        is_active: bool | None = None,
    ) -> User:
        """Modifie le rôle et/ou l'état d'activation d'un compte.

        Un administrateur ne peut pas se rétrograder ou se désactiver lui-même :
        l'instance pourrait se retrouver sans aucun administrateur.
        """
        if user_id == acting_admin_id:
            raise SelfModificationError("Un administrateur ne peut pas modifier son propre compte.")
        user = await self._repo.update(user_id, role=role, is_active=is_active)
        if user is None:
            raise UserNotFoundError(_NOT_FOUND)
        return user

    async def delete_user(self, user_id: UUID, *, acting_admin_id: UUID) -> None:
        """Supprime le compte et ses données associées (RGPD — droit à l'effacement)."""
        if user_id == acting_admin_id:
            raise SelfModificationError(
                "Un administrateur ne peut pas supprimer son propre compte."
            )
        if not await self._repo.delete(user_id):
            raise UserNotFoundError(_NOT_FOUND)
