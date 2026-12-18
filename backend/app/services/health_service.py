"""Health-check logic.

The health check never calls the external AI provider (the assistant must
not make health endpoints depend on a third party). The dependency verified
here is the configured SQLite scan store; the check itself never creates a
missing database file. Only SQLite URLs are accepted by settings validation;
other schemes are still reported as ``skipped`` defensively (and are never
echoed back, since URLs may contain credentials).
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import Settings
from app.core.database import parse_sqlite_url
from app.schemas.health import HealthCheck, HealthResponse
from app.services.scan_store import ScanStore


class HealthService:
    def __init__(
        self,
        settings: Settings,
        provider_name: str,
        scan_store: ScanStore | None = None,
    ) -> None:
        self._settings = settings
        self._provider_name = provider_name
        self._scan_store = scan_store

    def get_health(self) -> HealthResponse:
        checks = {
            "api": HealthCheck(status="ok"),
            "database": self._database_check(),
            # Informational only: reports which provider is configured,
            # never whether the external provider is reachable.
            "ai_provider": HealthCheck(
                status="ok", detail=f"provider={self._provider_name}"
            ),
        }
        required_ok = checks["database"].status != "unavailable"
        return HealthResponse(
            status="ok" if required_ok else "degraded",
            service=self._settings.app_name,
            version=self._settings.app_version,
            timestamp=datetime.now(timezone.utc),
            checks=checks,
        )

    def is_ready(self, health: HealthResponse | None = None) -> bool:
        health = health or self.get_health()
        return health.checks["database"].status != "unavailable"

    def _database_check(self) -> HealthCheck:
        url = self._settings.database_url
        if self._scan_store is not None:
            if self._scan_store.ready:
                return self._scan_store.health_status()
            if self._scan_store.failed:
                return HealthCheck(
                    status="unavailable", detail="Database is not reachable."
                )
        if not url:
            return HealthCheck(
                status="unavailable", detail="No backend database configured."
            )
        if url.startswith("sqlite"):
            return self._sqlite_check(url)
        return HealthCheck(
            status="skipped",
            detail="Database URL configured but only SQLite is supported by this backend.",
        )

    @staticmethod
    def _sqlite_check(url: str) -> HealthCheck:
        # Supports SQLAlchemy-style SQLite URLs:
        #   sqlite:///:memory:        -> ":memory:"
        #   sqlite:///relative.db     -> "relative.db"
        #   sqlite:////abs/path.db    -> "/abs/path.db"
        try:
            db_path = parse_sqlite_url(url)
            if db_path == ":memory:":
                conn = sqlite3.connect(":memory:", timeout=2)
            else:
                target = Path(db_path)
                if not target.is_file():
                    return HealthCheck(
                        status="unavailable", detail="Database is not reachable."
                    )
                uri = f"{target.resolve().as_uri()}?mode=rw"
                conn = sqlite3.connect(uri, uri=True, timeout=2)
            try:
                conn.execute("SELECT 1")
            finally:
                conn.close()
        except (sqlite3.Error, OSError, ValueError):
            return HealthCheck(
                status="unavailable", detail="Database is not reachable."
            )
        return HealthCheck(status="ok", detail="SQLite scan store ready.")
