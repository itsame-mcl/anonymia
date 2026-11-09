"""Journalisation structurée (JSON) et contexte de requête.

Deux responsabilités transverses, volontairement regroupées hors des couches
métier :

- `configure_logging` installe un formateur JSON sur le logger racine. Les
  champs passés via `extra=` sont sérialisés (ils sont silencieusement perdus
  avec le formateur par défaut de `logging`).
- `current_user_var` porte l'identifiant de l'utilisateur authentifié pendant
  le traitement d'une requête. Il est renseigné par la couche présentation et
  lu par le formateur, ce qui attribue chaque ligne de log (dont la
  consommation de tokens LLM) à un compte sans propager l'identité dans les
  signatures des couches inférieures. `ContextVar` est propagé aux tâches
  créées par `asyncio.gather`, donc aux appels LLM parallèles.

Règle : aucun contenu utilisateur ni secret ne doit figurer dans un log.
Les modules journalisent des hashes, des longueurs, des compteurs et des
noms de patterns — jamais le texte soumis ni les PII détectées.
"""

import json
import logging
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

current_user_var: ContextVar[str | None] = ContextVar("anonymia_current_user", default=None)

# Attributs standards d'un LogRecord : tout autre attribut provient de `extra=`.
_STANDARD_ATTRS: frozenset[str] = frozenset(
    {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
        "asctime",
        "taskName",
    }
)
_MAX_FIELD_CHARS: int = 500


def _safe(value: object) -> object:
    """Rend une valeur sérialisable en JSON et borne la taille des chaînes."""
    if isinstance(value, str):
        return value if len(value) <= _MAX_FIELD_CHARS else value[:_MAX_FIELD_CHARS] + "…"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {str(k): _safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_safe(v) for v in value]
    return _safe(str(value))


class JsonFormatter(logging.Formatter):
    """Une ligne JSON par enregistrement, champs `extra` inclus."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
        }
        user = current_user_var.get()
        if user is not None:
            payload["user"] = user
        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and not key.startswith("_"):
                payload[key] = _safe(value)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class _AnonymiaJsonHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """Marqueur de type : permet à configure_logging d'être idempotente."""


def configure_logging(level: str = "INFO") -> None:
    """Installe (une seule fois) le handler JSON sur le logger racine.

    N'enlève pas les handlers déjà présents (ceux de pytest ou d'uvicorn
    par exemple) : elle ajoute le sien si absent et ajuste le niveau.
    """
    root = logging.getLogger()
    if not any(isinstance(h, _AnonymiaJsonHandler) for h in root.handlers):
        handler = _AnonymiaJsonHandler()
        handler.setFormatter(JsonFormatter())
        root.addHandler(handler)
    root.setLevel(level.upper())
