"""Scan-history sync endpoint tests (SQLite store, device-scoped, idempotent)."""

from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.database import parse_sqlite_url
from tests.conftest import (
    CHAT_URL,
    HEALTH_URL,
    SCANS_SYNC_URL,
    SCANS_URL,
    make_client,
    make_settings,
)

DEVICE_A = "device-aaaa-1111-2222-333344445555"
DEVICE_B = "device-bbbb-6666-7777-888899990000"


def _scan(client_scan_id: str = "scan-1", **overrides) -> dict:
    base = {
        "client_scan_id": client_scan_id,
        "crop_name": "Tomato",
        "disease_name": "Tomato___Early_Blight",
        "disease_id": "tomato_early_blight",
        "confidence": 0.91,
        "scanned_at": "2026-12-16T10:00:00.000Z",
    }
    base.update(overrides)
    return base


def _sync(client, device_id: str, scans: list[dict]):
    return client.post(
        SCANS_SYNC_URL, json={"device_id": device_id, "scans": scans}
    )


def test_sync_creates_and_lists_scans(client):
    resp = _sync(
        client,
        DEVICE_A,
        [
            _scan("scan-1"),
            _scan("scan-2", confidence=0.5, scanned_at="2026-12-15T10:00:00.000Z"),
        ],
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    data = body["data"]
    assert data["device_id"] == DEVICE_A
    assert data["received"] == 2
    assert data["created"] == 2
    assert data["updated"] == 0
    assert [s["client_scan_id"] for s in data["scans"]] == ["scan-1", "scan-2"]
    assert all(s["status"] == "created" for s in data["scans"])
    assert all(isinstance(s["server_id"], int) for s in data["scans"])

    listed = client.get(SCANS_URL, params={"device_id": DEVICE_A})
    assert listed.status_code == 200
    list_data = listed.json()["data"]
    assert list_data["total"] == 2
    assert list_data["device_id"] == DEVICE_A
    first = list_data["scans"][0]
    assert first["client_scan_id"] == "scan-1"
    assert first["disease_name"] == "Tomato___Early_Blight"
    assert first["confidence"] == pytest.approx(0.91)
    assert first["scanned_at"].startswith("2026-12-16T10:00:00")
    assert "image_bytes" not in first
    assert "image_path" not in first


def test_sync_is_idempotent_and_updates_metadata(client):
    first = _sync(client, DEVICE_A, [_scan("scan-1"), _scan("scan-2")])
    assert first.status_code == 200

    repeat = _sync(client, DEVICE_A, [_scan("scan-1"), _scan("scan-2")])
    assert repeat.status_code == 200
    data = repeat.json()["data"]
    assert data["created"] == 0
    assert data["updated"] == 2
    assert all(s["status"] == "updated" for s in data["scans"])

    updated = _sync(
        client, DEVICE_A, [_scan("scan-1", confidence=0.42, disease_name="Early Blight")]
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["created"] == 0
    assert updated.json()["data"]["updated"] == 1

    listed = client.get(SCANS_URL, params={"device_id": DEVICE_A}).json()["data"]
    assert listed["total"] == 2
    record = next(s for s in listed["scans"] if s["client_scan_id"] == "scan-1")
    assert record["confidence"] == pytest.approx(0.42)
    assert record["disease_name"] == "Early Blight"


def test_scans_are_scoped_by_device(client):
    assert _sync(client, DEVICE_A, [_scan("scan-1")]).status_code == 200
    assert _sync(client, DEVICE_B, [_scan("scan-1", disease_name="Other")]).status_code == 200

    a = client.get(SCANS_URL, params={"device_id": DEVICE_A}).json()["data"]
    b = client.get(SCANS_URL, params={"device_id": DEVICE_B}).json()["data"]
    assert a["total"] == 1 and b["total"] == 1
    assert a["scans"][0]["disease_name"] == "Tomato___Early_Blight"
    assert b["scans"][0]["disease_name"] == "Other"
    # The same client_scan_id is valid independently on each device.
    assert a["scans"][0]["server_id"] != b["scans"][0]["server_id"]

    unknown = client.get(
        SCANS_URL, params={"device_id": "device-unknown-000000000"}
    ).json()["data"]
    assert unknown["total"] == 0
    assert unknown["scans"] == []


def test_list_orders_newest_first_and_paginates(client):
    scans = [
        _scan("scan-old", scanned_at="2026-12-14T08:00:00.000Z"),
        _scan("scan-new", scanned_at="2026-12-16T09:30:00.500Z"),
        _scan("scan-mid", scanned_at="2026-12-15T12:00:00.000Z"),
    ]
    assert _sync(client, DEVICE_A, scans).status_code == 200

    all_rows = client.get(SCANS_URL, params={"device_id": DEVICE_A}).json()["data"]
    assert [s["client_scan_id"] for s in all_rows["scans"]] == [
        "scan-new",
        "scan-mid",
        "scan-old",
    ]

    page = client.get(
        SCANS_URL, params={"device_id": DEVICE_A, "limit": 1, "offset": 1}
    ).json()["data"]
    assert page["total"] == 3
    assert page["limit"] == 1 and page["offset"] == 1
    assert [s["client_scan_id"] for s in page["scans"]] == ["scan-mid"]


def test_sync_rejects_non_metadata_fields(client):
    # Image bytes and local paths are never accepted or persisted.
    assert _sync(client, DEVICE_A, [_scan("scan-1", image_bytes="AAAA")]).status_code == 422
    assert _sync(client, DEVICE_A, [_scan("scan-1", image_path="/sdcard/x.jpg")]).status_code == 422
    assert client.post(
        SCANS_SYNC_URL,
        json={"device_id": DEVICE_A, "scans": [_scan("scan-1")], "image_bytes": "AAAA"},
    ).status_code == 422

    # The API response exposes metadata fields only (no image bytes/path).
    assert _sync(client, DEVICE_A, [_scan("scan-1")]).status_code == 200
    record = client.get(SCANS_URL, params={"device_id": DEVICE_A}).json()["data"]["scans"][0]
    assert set(record) == {
        "server_id",
        "client_scan_id",
        "crop_name",
        "disease_name",
        "disease_id",
        "confidence",
        "scanned_at",
        "received_at",
    }


@pytest.mark.parametrize(
    "mutate",
    [
        lambda s: s.update(confidence=1.5),
        lambda s: s.update(confidence=-0.1),
        lambda s: s.update(confidence=True),
        lambda s: s.update(disease_name="   "),
        lambda s: s.update(scanned_at="1999-12-31T23:59:59Z"),
        lambda s: s.update(client_scan_id="bad id with spaces"),
        lambda s: s.update(unknown_field="x"),
    ],
)
def test_sync_validation_errors(client, mutate):
    scan = _scan("scan-1")
    mutate(scan)
    resp = _sync(client, DEVICE_A, [scan])
    assert resp.status_code == 422
    body = resp.json()
    assert body["success"] is False
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["details"]


@pytest.mark.parametrize(
    "payload",
    [
        {"device_id": "short", "scans": [_scan("scan-1")]},
        {"device_id": "bad device id!", "scans": [_scan("scan-1")]},
        {"device_id": DEVICE_A, "scans": []},
        {"device_id": DEVICE_A, "scans": [_scan(f"scan-{i}") for i in range(101)]},
        {"device_id": DEVICE_A, "scans": [_scan("scan-1")], "extra": 1},
    ],
)
def test_sync_rejects_invalid_payloads(client, payload):
    resp = client.post(SCANS_SYNC_URL, json=payload)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_list_validates_query_params(client):
    assert client.get(SCANS_URL).status_code == 422
    assert client.get(SCANS_URL, params={"device_id": "short"}).status_code == 422
    assert client.get(SCANS_URL, params={"device_id": DEVICE_A, "limit": 201}).status_code == 422
    assert client.get(SCANS_URL, params={"device_id": DEVICE_A, "limit": 0}).status_code == 422
    assert client.get(SCANS_URL, params={"device_id": DEVICE_A, "offset": -1}).status_code == 422


def test_sync_handles_zero_confidence_and_naive_timestamp(client):
    scan = _scan(
        "scan-1",
        confidence=0.0,
        scanned_at="2026-12-16T10:00:00",
        crop_name="  Tomato  ",
        disease_id="  ",
    )
    resp = _sync(client, DEVICE_A, [scan])
    assert resp.status_code == 200
    listed = client.get(SCANS_URL, params={"device_id": DEVICE_A}).json()["data"]
    record = listed["scans"][0]
    assert record["confidence"] == 0.0
    assert record["crop_name"] == "Tomato"
    assert record["disease_id"] is None
    assert record["scanned_at"].startswith("2026-12-16T10:00:00")


def test_sync_persists_across_app_restarts(tmp_path: Path):
    db_file = tmp_path / "data" / "plant_health.db"
    url = f"sqlite:///{db_file}"
    with make_client(database_url=url) as first:
        assert _sync(first, DEVICE_A, [_scan("scan-1")]).status_code == 200
    assert db_file.is_file()

    with make_client(database_url=url) as second:
        listed = second.get(SCANS_URL, params={"device_id": DEVICE_A})
        assert listed.status_code == 200
        assert listed.json()["data"]["total"] == 1
        # Idempotency survives a restart because the row is still there.
        again = _sync(second, DEVICE_A, [_scan("scan-1")])
        assert again.status_code == 200
        assert again.json()["data"]["created"] == 0
        assert again.json()["data"]["updated"] == 1
        health = second.get(HEALTH_URL).json()
        assert health["status"] == "ok"
        assert health["checks"]["database"]["status"] == "ok"


def test_store_unavailable_returns_503_for_scans_and_degrades_health(tmp_path: Path):
    blocker = tmp_path / "not_a_directory"
    blocker.write_text("x", encoding="utf-8")
    missing = blocker / "blocked.db"
    with make_client(database_url=f"sqlite:///{missing}") as client:
        sync = _sync(client, DEVICE_A, [_scan("scan-1")])
        assert sync.status_code == 503
        body = sync.json()
        assert body["success"] is False
        assert body["error"]["code"] == "DATABASE_UNAVAILABLE"
        assert "Traceback" not in body["error"]["message"]

        listed = client.get(SCANS_URL, params={"device_id": DEVICE_A})
        assert listed.status_code == 503
        assert listed.json()["error"]["code"] == "DATABASE_UNAVAILABLE"

        assert client.get(HEALTH_URL).json()["status"] == "degraded"
        assert client.get(f"{HEALTH_URL}/ready").status_code == 503
        # The assistant does not depend on the scan store.
        chat = client.post(CHAT_URL, json={"message": "hello", "language": "en"})
        assert chat.status_code == 200
    assert not missing.exists()


def test_sync_is_protected_by_rate_limit_and_size_cap():
    with make_client(rate_limit_requests=1) as client:
        assert _sync(client, DEVICE_A, [_scan("scan-1")]).status_code == 200
        limited = _sync(client, DEVICE_A, [_scan("scan-2")])
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "RATE_LIMITED"
        assert limited.headers.get("retry-after")

    with make_client(max_request_bytes=64) as client:
        big = _sync(client, DEVICE_A, [_scan("scan-1")])
        assert big.status_code == 413
        assert big.json()["error"]["code"] == "REQUEST_TOO_LARGE"
        assert big.json()["success"] is False


def test_default_database_url_is_sqlite_and_normalized(tmp_path: Path):
    default_url = Settings(_env_file=None).database_url
    assert default_url.startswith("sqlite:///")
    assert parse_sqlite_url(default_url).endswith("plant_health.db")

    assert make_settings(database_url="").database_url.startswith("sqlite:///")
    assert make_settings(database_url=None).database_url.startswith("sqlite:///")
    assert parse_sqlite_url("sqlite:///:memory:") == ":memory:"
    assert parse_sqlite_url("sqlite:////data/plant_health.db") == "/data/plant_health.db"
    assert parse_sqlite_url("sqlite:///C:/data/plant_health.db") == "C:/data/plant_health.db"
    with pytest.raises(ValueError):
        make_settings(database_url="postgresql://user:pass@host/db")
