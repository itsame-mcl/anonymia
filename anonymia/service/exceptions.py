"""Exceptions métier d'Anonymia.

Règle : les couches service et présentation ne doivent jamais propager
d'exceptions techniques (psycopg.Error, httpx.HTTPError, etc.). Toute
erreur infrastructure est convertie en l'une des exceptions ci-dessous
avant de remonter dans la pile d'appel.
"""


class AnonymiaError(Exception):
    """Classe de base pour toutes les erreurs métier d'Anonymia."""


class DetectionError(AnonymiaError):
    """Erreur survenue lors de la détection des PII."""


class LLMUnavailableError(DetectionError):
    """Le service LLM est indisponible (timeout, 503, etc.).

    Le pipeline doit continuer en mode dégradé (regex seules) quand cette
    exception est levée.
    """


class AnonymizationError(AnonymiaError):
    """Erreur survenue lors de l'application d'une stratégie d'anonymisation."""


class PersistenceError(AnonymiaError):
    """Erreur survenue lors d'une opération de persistance (BDD)."""


class AuthenticationError(AnonymiaError):
    """Identifiants incorrects ou token invalide."""


class AuthorizationError(AnonymiaError):
    """L'utilisateur authentifié n'a pas le rôle requis pour cette action."""
