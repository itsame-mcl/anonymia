"""Mots de passe : politique de longueur, hachage et vérification.

Exception assumée à la règle « pas de bibliothèque externe dans service/ » :
bcrypt (ici) et PyJWT (auth_service.py) sont des primitives cryptographiques
pures, sans I/O ni état — les isoler derrière un port n'apporterait ni
testabilité ni mode dégradé. La règle vise les dépendances d'infrastructure
(psycopg, openai, spaCy…).

bcrypt coûte ~0,2 s de CPU par appel : hachage et vérification sont délégués
au thread pool pour ne pas bloquer l'event loop (une rafale de logins
sérialiserait sinon toute l'instance).
"""

import asyncio

import bcrypt

from anonymia.service.exceptions import InvalidPasswordError

MIN_PASSWORD_LENGTH: int = 8
# bcrypt ignore (versions < 5) ou refuse (versions >= 5) les mots de passe de
# plus de 72 octets.
MAX_PASSWORD_BYTES: int = 72


def check_password_policy(password: str) -> None:
    """Lève InvalidPasswordError si le mot de passe est hors bornes."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidPasswordError(
            f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} caractères."
        )
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        raise InvalidPasswordError(
            f"Le mot de passe ne peut pas dépasser {MAX_PASSWORD_BYTES} octets."
        )


def _hash(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _verify(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hash, password)


async def verify_password(password: str, hashed: str) -> bool:
    return await asyncio.to_thread(_verify, password, hashed)


# Hash factice comparé quand le compte n'existe pas. Sans lui, la réponse
# « compte inconnu » serait ~100 ms plus rapide que « mot de passe erroné »
# (bcrypt sauté), ce qui permettrait d'énumérer les comptes existants par
# chronométrage — le message d'erreur générique ne suffit pas.
DUMMY_HASH: str = _hash("dummy-password-egalisation-timing")
