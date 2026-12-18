"""Scan-history sync business logic (device-scoped, idempotent)."""

from app.schemas.scans import (
    ScanListData,
    ScanRecordOut,
    ScanSyncData,
    ScanSyncRequest,
    SyncedScan,
)
from app.services.scan_store import ScanStore, format_utc_timestamp


class ScanService:
    def __init__(self, store: ScanStore) -> None:
        self._store = store

    def sync_scans(self, payload: ScanSyncRequest) -> ScanSyncData:
        prepared = [
            {
                "client_scan_id": scan.client_scan_id,
                "crop_name": scan.crop_name,
                "disease_name": scan.disease_name,
                "disease_id": scan.disease_id,
                "confidence": float(scan.confidence),
                "scanned_at": format_utc_timestamp(scan.scanned_at),
            }
            for scan in payload.scans
        ]
        result = self._store.upsert_scans(payload.device_id, prepared)
        return ScanSyncData(
            device_id=payload.device_id,
            received=len(prepared),
            created=result["created"],
            updated=result["updated"],
            scans=[SyncedScan(**item) for item in result["scans"]],
        )

    def list_scans(
        self, device_id: str, *, limit: int, offset: int
    ) -> ScanListData:
        total, rows = self._store.list_scans(
            device_id, limit=limit, offset=offset
        )
        return ScanListData(
            device_id=device_id,
            total=total,
            limit=limit,
            offset=offset,
            scans=[
                ScanRecordOut(
                    server_id=row["id"],
                    client_scan_id=row["client_scan_id"],
                    crop_name=row["crop_name"],
                    disease_name=row["disease_name"],
                    disease_id=row["disease_id"],
                    confidence=row["confidence"],
                    scanned_at=row["scanned_at"],
                    received_at=row["received_at"],
                )
                for row in rows
            ],
        )
