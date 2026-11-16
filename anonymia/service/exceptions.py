"""Exceptions métier d'Anonymia.

Règle : les couches service et présentation ne doivent jamais propager
d'exceptions techniques (psycopg.Error, openai.OpenAIError, etc.). Toute
erreur d'infrastructure est convertie en l'une des exceptions ci-dessous
avant de remonter dans la pile d'appel.
"""


class AnonymiaError(Exception):
    """Classe de base pour toutes les erreurs métier d'Anonymia."""


class LLMUnavailableError(AnonymiaError):
    """Le service LLM est indisponible (timeout, 503, réponse non-JSON…).

    Le pipeline doit continuer en mode dégradé (regex seules) quand cette
    exception est levée.
    """


class PersistenceError(AnonymiaError):
    """Erreur survenue lors d'une opération de persistance (BDD)."""


class AuthenticationError(AnonymiaError):
    """Identifiants incorrects, token invalide ou compte inactif."""


class InvalidPasswordError(AnonymiaError):
    """Le mot de passe proposé ne respecte pas la politique (longueur)."""


class UserAlreadyExistsError(AnonymiaError):
    """Le nom d'utilisateur demandé est déjà pris."""


class UserNotFoundError(AnonymiaError):
    """Aucun compte ne correspond à l'identifiant fourni."""


class SelfModificationError(AnonymiaError):
    """Un administrateur tente de modifier ou supprimer son propre compte."""
