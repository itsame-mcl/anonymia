"""Limitation de débit en mémoire (fenêtre glissante).

Implémentation volontairement simple, sans dépendance externe : un compteur
par clé (adresse IP ou identifiant utilisateur) sur une fenêtre glissante.
Les horodatages sont conservés dans un `deque` par clé et purgés à chaque
accès ; les clés inactives sont nettoyées périodiquement pour borner la
mémoire.

Limites assumées :
- l'état est local au processus : derrière plusieurs réplicas Kubernetes,
  chaque réplica applique sa propre limite (la limite effective est donc
  multipliée par le nombre de réplicas). Un store partagé (Redis) serait la
  suite logique, hors périmètre pédagogique ;
- l'adresse IP vue par l'application est celle du dernier saut réseau. Derrière
  un ingress, lancer uvicorn avec `--proxy-headers --forwarded-allow-ips`.

La pénalité (`penalize`) permet de faire payer plus cher une requête jugée
adversariale (FO3/M7) : un compte qui multiplie les tentatives d'injection
atteint sa limite plus vite qu'un usage normal.
"""

import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass


class SlidingWindowRateLimiter:
    """Compteur à fenêtre glissante, une file d'horodatages par clé."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._last_cleanup: float = clock()

    def check(self, key: str, *, limit: int, window_seconds: float) -> float | None:
        """Enregistre une requête pour `key`.

        Retourne None si la requête est acceptée, sinon le nombre de secondes
        à attendre avant qu'une place se libère (pour l'en-tête Retry-After).
        """
        now = self._clock()
        bucket = self._hits.setdefault(key, deque())
        self._prune(bucket, now - window_seconds)
        if len(bucket) >= limit:
            return max(bucket[0] + window_seconds - now, 0.0)
        bucket.append(now)
        self._maybe_cleanup(now, window_seconds)
        return None

    def penalize(self, key: str, cost: int) -> None:
        """Consomme `cost` places supplémentaires dans la fenêtre de `key`."""
        now = self._clock()
        bucket = self._hits.setdefault(key, deque())
        bucket.extend([now] * max(cost, 0))

    def remaining(self, key: str, *, limit: int, window_seconds: float) -> int:
        now = self._clock()
        bucket = self._hits.get(key)
        if bucket is None:
            return limit
        self._prune(bucket, now - window_seconds)
        return max(limit - len(bucket), 0)

    @staticmethod
    def _prune(bucket: deque[float], threshold: float) -> None:
        while bucket and bucket[0] <= threshold:
            bucket.popleft()

    def _maybe_cleanup(self, now: float, window_seconds: float) -> None:
        """Supprime les clés sans activité récente (au plus une fois par fenêtre)."""
        if now - self._last_cleanup < window_seconds:
            return
        self._last_cleanup = now
        threshold = now - window_seconds
        for key in [k for k, b in self._hits.items() if not b or b[-1] <= threshold]:
            del self._hits[key]


@dataclass(frozen=True, slots=True, kw_only=True)
class RateLimitTicket:
    """Référence à la clé limitée pour la requête en cours.

    Permet aux routes d'appliquer une pénalité a posteriori (injection
    détectée) sans connaître l'implémentation du limiteur.
    """

    limiter: SlidingWindowRateLimiter | None
    key: str

    def penalize(self, cost: int) -> None:
        if self.limiter is not None and cost > 0:
            self.limiter.penalize(self.key, cost)
