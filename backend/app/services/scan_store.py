"""SQLite-backed, device-scoped scan-history store (metadata only).

Only detection metadata is persisted: crop/disease names, an optional disease
id, the on-device confidence and scan timestamp. Image bytes and local file
paths are never accepted by the API and never stored here.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.database import parse_sqlite_url
from app.core.exceptions import DatabaseUnavailableError
from app.schemas.health import HealthCheck

logger = logging.getLogger("app.services.scan_store")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    client_scan_id TEXT NOT NULL,
    crop_name TEXT,
    disease_name TEXT NOT NULL,
    disease_id TEXT,
    confidence REAL NOT NULL,
    scanned_at TEXT NOT NULL,
    received_at TEXT NOT NULL,
    UNIQUE(device_id, client_scan_id)
);
CREATE INDEX IF NOT EXISTS idx_scans_device_scanned_at
    ON scans(device_id, scanned_at DESC, id DESC);
"""

_SCAN_COLUMNS = (
    "id, device_id, client_scan_id, crop_name, disease_name, disease_id, "
    "confidence, scanned_at, received_at"
)


def format_utc_timestamp(value: datetime) -> str:
    """Canonical, lexicographically sortable UTC timestamp string."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class ScanStore:
    """Thread-safe wrapper around a single SQLite connection.

    One connection is kept for the process lifetime so ``:memory:`` databases
    work in tests and WAL mode stays active for file databases. Callers may
    invoke the blocking methods from FastAPI's threadpool.
    """

    def __init__(self, database_url: str) -> None:
        self._database_url = database_url
        self._lock = threading.RLock()
        self._connection: sqlite3.Connection | None = None
        self._init_attempted = False

    @property
    def ready(self) -> bool:
        with self._lock:
            return self._connection is not None

    @property
    def failed(self) -> bool:
        with self._lock:
            return self._init_attempted and self._connection is None

    def initialize(self) -> bool:
        """Open the database and ensure the schema exists.

        Returns ``True`` when the store is ready. Failures are logged and
        recorded so health checks report ``unavailable`` and scan endpoints
        return a clean 503 instead of crashing startup.
        """
        with self._lock:
            if self._connection is not None:
                return True
            self._init_attempted = True
            connection: sqlite3.Connection | None = None
            try:
                path = parse_sqlite_url(self._database_url)
                if path == ":memory:":
                    target = ":memory:"
                else:
                    file_path = Path(path).expanduser()
                    parent = file_path.parent
                    if str(parent) not in ("", "."):
                        parent.mkdir(parents=True, exist_ok=True)
                    target = str(file_path)
                connection = sqlite3.connect(
                    target, timeout=5.0, check_same_thread=False
                )
                connection.row_factory = sqlite3.Row
                if target != ":memory:":
                    connection.execute("PRAGMA journal_mode=WAL")
                    connection.execute("PRAGMA synchronous=NORMAL")
                connection.execute("PRAGMA busy_timeout=5000")
                connection.executescript(_SCHEMA)
                self._connection = connection
                logger.info("SQLite scan store ready.")
                return True
            except (sqlite3.Error, OSError, ValueError) as exc:
                logger.warning(
                    "Scan store unavailable (%s): %s",
                    self._database_url,
                    exc,
                )
                if connection is not None:
                    try:
                        connection.close()
                    except sqlite3.Error:
                        pass
                return False

    def close(self) -> None:
        with self._lock:
            if self._connection is not None:
                try:
                    self._connection.close()
                except sqlite3.Error:
                    pass
                self._connection = None

    def health_status(self) -> HealthCheck:
        """Report whether the persistent store connection is usable."""
        with self._lock:
            connection = self._connection
            if connection is None:
                return HealthCheck(
                    status="unavailable", detail="Database is not reachable."
                )
            try:
                connection.execute("SELECT 1").fetchone()
            except sqlite3.Error:
                return HealthCheck(
                    status="unavailable", detail="Database is not reachable."
                )
        return HealthCheck(status="ok", detail="SQLite scan store ready.")

    def upsert_scans(
        self, device_id: str, scans: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Insert or update scans, keyed by ``(device_id, client_scan_id)``."""
        now = format_utc_timestamp(datetime.now(timezone.utc))
        results: list[dict[str, Any]] = []
        created = 0
        updated = 0
        with self._lock:
            connection = self._require_connection()
            try:
                with connection:
                    for scan in scans:
                        row = connection.execute(
                            "SELECT id FROM scans "
                            "WHERE device_id = ? AND client_scan_id = ?",
                            (device_id, scan["client_scan_id"]),
                        ).fetchone()
                        if row is None:
                            cursor = connection.execute(
                                "INSERT INTO scans (device_id, client_scan_id, "
                                "crop_name, disease_name, disease_id, confidence, "
                                "scanned_at, received_at) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                (
                                    device_id,
                                    scan["client_scan_id"],
                                    scan["crop_name"],
                                    scan["disease_name"],
                                    scan["disease_id"],
                                    scan["confidence"],
                                    scan["scanned_at"],
                                    now,
                                ),
                            )
                            server_id = int(cursor.lastrowid)
                            status = "created"
                            created += 1
                        else:
                            server_id = int(row["id"])
                            connection.execute(
                                "UPDATE scans SET crop_name = ?, disease_name = ?, "
                                "disease_id = ?, confidence = ?, scanned_at = ? "
                                "WHERE id = ?",
                                (
                                    scan["crop_name"],
                                    scan["disease_name"],
                                    scan["disease_id"],
                                    scan["confidence"],
                                    scan["scanned_at"],
                                    server_id,
                                ),
                            )
                            status = "updated"
                            updated += 1
                        results.append(
                            {
                                "client_scan_id": scan["client_scan_id"],
                                "server_id": server_id,
                                "status": status,
                            }
                        )
            except sqlite3.Error as exc:
                logger.warning("Scan store write failed: %s", exc)
                raise DatabaseUnavailableError() from exc
        return {"created": created, "updated": updated, "scans": results}

    def list_scans(
        self, device_id: str, *, limit: int, offset: int
    ) -> tuple[int, list[dict[str, Any]]]:
        """Return ``(total, rows)`` for one device, newest scan first."""
        with self._lock:
            connection = self._require_connection()
            try:
                total_row = connection.execute(
                    "SELECT COUNT(*) AS total FROM scans WHERE device_id = ?",
                    (device_id,),
                ).fetchone()
                rows = connection.execute(
                    f"SELECT {_SCAN_COLUMNS} FROM scans WHERE device_id = ? "
                    "ORDER BY scanned_at DESC, id DESC LIMIT ? OFFSET ?",
                    (device_id, limit, offset),
                ).fetchall()
            except sqlite3.Error as exc:
                logger.warning("Scan store read failed: %s", exc)
                raise DatabaseUnavailableError() from exc
        return int(total_row["total"]), [dict(row) for row in rows]

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            # Retry once in case startup happened before the database path
            # became available (for example a freshly mounted volume).
            if not self.initialize() or self._connection is None:
                raise DatabaseUnavailableError()
        return self._connection
