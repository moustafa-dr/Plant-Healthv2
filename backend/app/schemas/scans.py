"""Scan-history sync request/response schemas (strict, metadata only)."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.sanitize import clean_single_line

MIN_DEVICE_ID_LENGTH = 8
MAX_DEVICE_ID_LENGTH = 64
DEVICE_ID_PATTERN = r"^[A-Za-z0-9_-]{8,64}$"
MAX_CLIENT_SCAN_ID_LENGTH = 80
CLIENT_SCAN_ID_PATTERN = r"^[A-Za-z0-9_.:-]{1,80}$"
MAX_SCANS_PER_SYNC = 100
MAX_CROP_LENGTH = 80
MAX_DISEASE_LENGTH = 160
MAX_DISEASE_ID_LENGTH = 120
MIN_SCANNED_AT = datetime(2000, 1, 1, tzinfo=timezone.utc)
MAX_SCANNED_AT = datetime(2100, 1, 1, tzinfo=timezone.utc)


class ScanCreate(BaseModel):
    """One on-device scan record (never includes image bytes or file paths)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    client_scan_id: str = Field(
        min_length=1,
        max_length=MAX_CLIENT_SCAN_ID_LENGTH,
        pattern=CLIENT_SCAN_ID_PATTERN,
    )
    crop_name: str | None = Field(default=None, max_length=MAX_CROP_LENGTH)
    disease_name: str = Field(min_length=1, max_length=MAX_DISEASE_LENGTH)
    disease_id: str | None = Field(default=None, max_length=MAX_DISEASE_ID_LENGTH)
    confidence: float = Field(ge=0.0, le=1.0)
    scanned_at: datetime

    @field_validator("confidence", mode="before")
    @classmethod
    def _reject_bool_confidence(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("confidence must be a number, not a boolean")
        return value

    @field_validator("scanned_at", mode="after")
    @classmethod
    def _normalize_scanned_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        value = value.astimezone(timezone.utc)
        if not (MIN_SCANNED_AT <= value <= MAX_SCANNED_AT):
            raise ValueError("scanned_at must be between 2000-01-01 and 2100-01-01")
        return value

    @field_validator("crop_name", "disease_id", mode="after")
    @classmethod
    def _clean_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_single_line(value)
        return cleaned or None

    @field_validator("disease_name", mode="after")
    @classmethod
    def _clean_disease_name(cls, value: str) -> str:
        cleaned = clean_single_line(value)
        if not cleaned:
            raise ValueError("disease_name must not be empty")
        return cleaned

    @field_validator("client_scan_id", mode="after")
    @classmethod
    def _clean_client_scan_id(cls, value: str) -> str:
        cleaned = clean_single_line(value)
        if not cleaned:
            raise ValueError("client_scan_id must not be empty")
        return cleaned


class ScanSyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(
        min_length=MIN_DEVICE_ID_LENGTH,
        max_length=MAX_DEVICE_ID_LENGTH,
        pattern=DEVICE_ID_PATTERN,
    )
    scans: list[ScanCreate] = Field(
        min_length=1, max_length=MAX_SCANS_PER_SYNC
    )


class SyncedScan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_scan_id: str
    server_id: int
    status: Literal["created", "updated"]


class ScanSyncData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str
    received: int
    created: int
    updated: int
    scans: list[SyncedScan]


class ScanRecordOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    server_id: int
    client_scan_id: str
    crop_name: str | None
    disease_name: str
    disease_id: str | None
    confidence: float
    scanned_at: datetime
    received_at: datetime


class ScanListData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str
    total: int
    limit: int
    offset: int
    scans: list[ScanRecordOut]
