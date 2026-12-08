"""Entités du domaine liées à la détection de données personnelles (PII)."""

from dataclasses import dataclass
from enum import StrEnum


class PIIType(StrEnum):
    """Types de données personnelles détectables.

    Cercle 1 (obligatoires) : PERSON, EMAIL, PHONE, NIR, IBAN, ADDRESS_FULL
    Cercle 2 (selon contexte) : LOCATION, DATE_OF_BIRTH, LICENSE_PLATE, PASSPORT, ORG
    Cercle 3 : non implémentés en v1 (voir guide pédagogique annexe A).

    Note : l'UML utilise `DATE` — renommé en `DATE_OF_BIRTH` car seule la date
    de naissance est identifiante ; une date calendaire ordinaire ne l'est pas.
    """

    # Cercle 1
    PERSON = "PERSON"
    EMAIL = "EMAIL"
    PHONE = "PHONE"
    NIR = "NIR"
    IBAN = "IBAN"
    ADDRESS_FULL = "ADDRESS_FULL"

    # Cercle 2
    LOCATION = "LOCATION"
    DATE_OF_BIRTH = "DATE_OF_BIRTH"
    LICENSE_PLATE = "LICENSE_PLATE"
    PASSPORT = "PASSPORT"
    ORG = "ORG"

    # Fallback pour les types renvoyés par le LLM qui ne sont pas (encore) dans l'enum
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True, kw_only=True)
class PIISpan:
    """Occurrence d'une PII dans un document.

    Les positions `start` et `end` sont en caractères (indexation Python),
    end exclu : `document[start:end] == text` doit toujours être vérifié.
    """

    type: PIIType
    start: int
    end: int
    text: str
    confidence: float
    detector_name: str
