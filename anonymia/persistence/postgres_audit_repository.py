from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from anonymia.persistence.database import Connection
from anonymia.service.entities.audit import AuditEntry
from anonymia.service.exceptions import PersistenceError


def _row_to_audit_entry(row: dict[str, Any]) -> AuditEntry:
    return AuditEntry(
        id=row["id"],
        user_id=row["user_id"],
        timestamp=row["timestamp"],
        source_hash=row["source_hash"],
        pii_summary=row["pii_summary"],
        detectors_used=row["detectors_used"],
        injection_attempt=row["injection_attempt"],
        strategy=row["strategy"],
        username=row["username"],
    )


class PostgresAuditRepository:
    def __init__(self, conn: Connection) -> None:
        self._conn = conn

    async def create(self, entry: AuditEntry) -> None:
        try:
            await self._conn.execute(
                """
                INSERT INTO audit_entries
                    (id, user_id, timestamp, source_hash, pii_summary,
                     detectors_used, injection_attempt, strategy)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    entry.id,
                    entry.user_id,
                    entry.timestamp,
                    entry.source_hash,
                    Jsonb(entry.pii_summary),
                    entry.detectors_used,
                    entry.injection_attempt,
                    entry.strategy,
                ),
            )
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la création de l'entrée d'audit") from exc

    async def find_all(
        self,
        *,
        username: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry]:
        """Page d'entrées d'audit, de la plus récente à la plus ancienne.

        Chaque filtre est neutralisé quand son paramètre vaut None
        (`%(x)s IS NULL OR …`) : la requête reste statique, sans assemblage
        de SQL selon les filtres présents.
        """
        try:
            cur = await self._conn.execute(
                """
                SELECT ae.id, ae.user_id, u.username, ae.timestamp, ae.source_hash,
                       ae.pii_summary, ae.detectors_used, ae.injection_attempt, ae.strategy
                FROM audit_entries ae
                LEFT JOIN users u ON ae.user_id = u.id
                WHERE (%(username)s::text IS NULL OR u.username = %(username)s)
                  AND (%(date_from)s::timestamptz IS NULL OR ae.timestamp >= %(date_from)s)
                  AND (%(date_to)s::timestamptz IS NULL OR ae.timestamp <= %(date_to)s)
                ORDER BY ae.timestamp DESC
                LIMIT %(limit)s OFFSET %(offset)s
                """,
                {
                    "username": username,
                    "date_from": date_from,
                    "date_to": date_to,
                    "limit": limit,
                    "offset": offset,
                },
            )
            rows = await cur.fetchall()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la lecture des entrées d'audit") from exc

        return [_row_to_audit_entry(row) for row in rows]
