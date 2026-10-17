import logging
from datetime import datetime
from typing import Any

import psycopg
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from anonymia.service.entities.audit import AuditEntry
from anonymia.service.exceptions import PersistenceError

logger = logging.getLogger(__name__)


def _row_to_audit_entry(row: dict[str, Any]) -> AuditEntry:
    return AuditEntry(
        id=row["id"],
        user_id=row["user_id"],
        timestamp=row["timestamp"],
        source_hash=row["source_hash"],
        pii_summary=row["pii_summary"],
        detectors_used=list(row["detectors_used"]),
        injection_attempt=row["injection_attempt"],
        strategy=row["strategy"],
        username=row.get("username"),
    )


class PostgresAuditRepository:
    def __init__(self, conn: AsyncConnection[Any]) -> None:
        self._conn = conn

    async def create(self, entry: AuditEntry) -> None:
        try:
            async with self._conn.cursor() as cur:
                await cur.execute(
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
        query = """
            SELECT
                ae.id, ae.user_id, u.username, ae.timestamp,
                ae.source_hash, ae.pii_summary, ae.detectors_used,
                ae.injection_attempt, ae.strategy
            FROM audit_entries ae
            LEFT JOIN users u ON ae.user_id = u.id
            WHERE 1=1
        """
        params: list[Any] = []

        if username is not None:
            query += " AND u.username = %s"
            params.append(username)
        if date_from is not None:
            query += " AND ae.timestamp >= %s"
            params.append(date_from)
        if date_to is not None:
            query += " AND ae.timestamp <= %s"
            params.append(date_to)

        query += " ORDER BY ae.timestamp DESC LIMIT %s OFFSET %s"
        params.extend([limit, offset])

        try:
            async with self._conn.cursor(row_factory=dict_row) as cur:
                await cur.execute(query, params)
                rows = await cur.fetchall()
        except psycopg.Error as exc:
            raise PersistenceError("Erreur lors de la lecture des entrées d'audit") from exc

        return [_row_to_audit_entry(row) for row in rows]
