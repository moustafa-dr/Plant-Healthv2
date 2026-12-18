import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:multi_crop_disease_detector/models/scan_record.dart';
import 'package:multi_crop_disease_detector/services/api_service.dart';
import 'package:multi_crop_disease_detector/services/device_identity.dart';
import 'package:multi_crop_disease_detector/services/scan_sync_service.dart';
import 'package:multi_crop_disease_detector/services/scan_sync_store.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _FakeApi extends ApiService {
  _FakeApi() : super(baseUrl: 'https://sync.test');

  Future<ScanSyncResult> Function(String deviceId, List<ScanRecord> scans)?
  onSync;
  Future<BackendHealth> Function()? onHealth;
  final List<List<ScanRecord>> batches = [];
  String? lastDeviceId;

  @override
  Future<ScanSyncResult> syncScans({
    required String deviceId,
    required List<ScanRecord> scans,
  }) {
    lastDeviceId = deviceId;
    batches.add(List.of(scans));
    return onSync!(deviceId, scans);
  }

  @override
  Future<BackendHealth> fetchHealth() {
    return onHealth?.call() ??
        Future.value(
          const BackendHealth(
            status: 'ok',
            service: 'Plant Health Backend',
            version: '1.0.0',
            databaseStatus: 'ok',
            providerDetail: 'provider=mock',
          ),
        );
  }
}

class _FakeIdentity extends DeviceIdentity {
  _FakeIdentity(this.id);

  final String id;

  @override
  Future<String> getDeviceId() async => id;
}

class _MemoryStore implements ScanSyncStore {
  _MemoryStore(List<ScanRecord> records) : records = [...records];

  final List<ScanRecord> records;

  @override
  Future<List<ScanRecord>> getPendingScans({int limit = 100}) async {
    final pending = records.where((scan) => scan.syncedAt == null).toList()
      ..sort((a, b) => a.timestamp.compareTo(b.timestamp));
    return pending.take(limit).toList();
  }

  @override
  Future<int> countPendingScans() async =>
      records.where((scan) => scan.syncedAt == null).length;

  @override
  Future<void> markScansSynced(
    Iterable<String> clientScanIds,
    DateTime syncedAt,
  ) async {
    final ids = clientScanIds.toSet();
    for (var i = 0; i < records.length; i++) {
      final scan = records[i];
      if (scan.clientScanId != null && ids.contains(scan.clientScanId)) {
        records[i] = scan.copyWith(syncedAt: syncedAt);
      }
    }
  }
}

ScanRecord _scan(int index) {
  return ScanRecord(
    id: index + 1,
    clientScanId: 'scan-$index',
    imagePath: '/local/scan-$index.jpg',
    imageBytesBase64: 'AAAA',
    diseaseName: 'Tomato___Early_Blight',
    diseaseId: 'tomato_early_blight',
    confidence: 0.9,
    timestamp: DateTime.utc(2026, 12, 16, 10).add(Duration(minutes: index)),
    cropName: 'Tomato',
  );
}

void main() {
  setUp(() {
    SharedPreferences.resetStatic();
    SharedPreferences.setMockInitialValues({});
  });

  test('syncs pending scans in batches of 100 and marks acks synced', () async {
    final store = _MemoryStore([for (var i = 0; i < 150; i++) _scan(i)]);
    final api = _FakeApi()
      ..onSync = (deviceId, scans) async {
        final ids = [for (final scan in scans) scan.clientScanId!];
        return ScanSyncResult(
          ackedClientScanIds: ids,
          created: ids.length,
          updated: 0,
        );
      };
    final service = ScanSyncService.forTesting(
      api: api,
      identity: _FakeIdentity('device-test-123456'),
      store: store,
    );

    final outcome = await service.syncPending();

    expect(outcome.isSuccess, isTrue);
    expect(outcome.syncedCount, 150);
    expect(outcome.pendingCount, 0);
    expect(api.batches.map((batch) => batch.length).toList(), [100, 50]);
    expect(api.lastDeviceId, 'device-test-123456');
    // Oldest scans are synced first.
    expect(api.batches.first.first.clientScanId, 'scan-0');
    expect(api.batches.last.first.clientScanId, 'scan-100');
    expect(store.records.every((scan) => scan.isSynced), isTrue);
    expect(service.pendingCount, 0);
    expect(service.isSyncing, isFalse);
    expect(service.lastSyncedAt, isNotNull);

    final preferences = await SharedPreferences.getInstance();
    expect(
      preferences.getString(ScanSyncService.lastSyncedStorageKey),
      isNotNull,
    );
  });

  test('failure leaves pending scans queued for a later retry', () async {
    final store = _MemoryStore([_scan(0), _scan(1)]);
    final api = _FakeApi()
      ..onSync = (_, _) async => throw const ApiException(
        'NETWORK_ERROR',
        'Could not reach the backend.',
      );
    final service = ScanSyncService.forTesting(
      api: api,
      identity: _FakeIdentity('device-test-123456'),
      store: store,
    );

    final outcome = await service.syncPending();

    expect(outcome.isSuccess, isFalse);
    expect(outcome.errorCode, 'NETWORK_ERROR');
    expect(outcome.syncedCount, 0);
    expect(outcome.pendingCount, 2);
    expect(service.isSyncing, isFalse);
    expect(store.records.every((scan) => !scan.isSynced), isTrue);

    // Retry once the backend is reachable again.
    api.onSync = (_, scans) async => ScanSyncResult(
      ackedClientScanIds: [for (final scan in scans) scan.clientScanId!],
      created: scans.length,
      updated: 0,
    );
    final retry = await service.syncPending();
    expect(retry.isSuccess, isTrue);
    expect(retry.syncedCount, 2);
    expect(retry.pendingCount, 0);
  });

  test(
    'unacknowledged scans are not marked synced and the loop stops',
    () async {
      final store = _MemoryStore([_scan(0), _scan(1)]);
      final api = _FakeApi()
        ..onSync = (_, _) async => const ScanSyncResult(
          ackedClientScanIds: ['unknown-id'],
          created: 1,
          updated: 0,
        );
      final service = ScanSyncService.forTesting(
        api: api,
        identity: _FakeIdentity('device-test-123456'),
        store: store,
      );

      final outcome = await service.syncPending();

      expect(outcome.isSuccess, isFalse);
      expect(outcome.errorCode, 'NO_ACKNOWLEDGEMENT');
      expect(outcome.syncedCount, 0);
      expect(outcome.pendingCount, 2);
      expect(api.batches, hasLength(1));
      expect(store.records.every((scan) => !scan.isSynced), isTrue);
    },
  );

  test('empty queue succeeds without calling the API', () async {
    final api = _FakeApi()
      ..onSync = (_, _) async => fail('API must not be called');
    final service = ScanSyncService.forTesting(
      api: api,
      identity: _FakeIdentity('device-test-123456'),
      store: _MemoryStore([]),
    );

    final outcome = await service.syncPending();

    expect(outcome.isSuccess, isTrue);
    expect(outcome.syncedCount, 0);
    expect(outcome.pendingCount, 0);
    expect(api.batches, isEmpty);
  });

  test('concurrent syncPending calls share one in-flight run', () async {
    final completer = Completer<ScanSyncResult>();
    final store = _MemoryStore([_scan(0)]);
    final api = _FakeApi()..onSync = (_, _) => completer.future;
    final service = ScanSyncService.forTesting(
      api: api,
      identity: _FakeIdentity('device-test-123456'),
      store: store,
    );

    final first = service.syncPending();
    final second = service.syncPending();
    // Let the async run reach the API call.
    await Future<void>.delayed(const Duration(milliseconds: 10));
    expect(api.batches, hasLength(1));
    completer.complete(
      const ScanSyncResult(
        ackedClientScanIds: ['scan-0'],
        created: 1,
        updated: 0,
      ),
    );
    final results = await Future.wait([first, second]);

    expect(results[0].syncedCount, 1);
    expect(results[1].syncedCount, 1);
    expect(api.batches, hasLength(1));
    expect(store.records.single.isSynced, isTrue);
  });

  test('checkBackendHealth records health and failures', () async {
    final api = _FakeApi();
    final service = ScanSyncService.forTesting(
      api: api,
      identity: _FakeIdentity('device-test-123456'),
      store: _MemoryStore([]),
    );

    await service.checkBackendHealth();
    expect(service.isCheckingHealth, isFalse);
    expect(service.backendHealth?.isOk, isTrue);
    expect(service.healthErrorCode, isNull);

    api.onHealth = () async =>
        throw const ApiException('TIMEOUT', 'The server took too long.');
    await service.checkBackendHealth();
    expect(service.backendHealth, isNull);
    expect(service.healthErrorCode, 'TIMEOUT');
    expect(service.isCheckingHealth, isFalse);
  });

  test('setBaseUrl validates, persists and clears cached health', () async {
    final api = _FakeApi();
    final service = ScanSyncService.forTesting(
      api: api,
      identity: _FakeIdentity('device-test-123456'),
      store: _MemoryStore([]),
    );
    await service.checkBackendHealth();
    expect(service.backendHealth, isNotNull);

    expect(await service.setBaseUrl('ftp://not-http'), isFalse);
    expect(service.baseUrl, 'https://sync.test');

    expect(await service.setBaseUrl('192.168.1.20:8000/'), isTrue);
    expect(service.baseUrl, 'http://192.168.1.20:8000');
    expect(service.backendHealth, isNull);
    expect(service.healthErrorCode, isNull);

    final preferences = await SharedPreferences.getInstance();
    expect(
      preferences.getString(ScanSyncService.baseUrlStorageKey),
      'http://192.168.1.20:8000',
    );
  });

  test('loadSavedBaseUrl restores the URL chosen in Settings', () async {
    SharedPreferences.setMockInitialValues({
      ScanSyncService.baseUrlStorageKey: 'http://127.0.0.1:9000/',
    });
    final service = ScanSyncService.forTesting(
      api: _FakeApi(),
      identity: _FakeIdentity('device-test-123456'),
      store: _MemoryStore([]),
    );

    await service.loadSavedBaseUrl();

    expect(service.baseUrl, 'http://127.0.0.1:9000');
  });

  test('ScanRecord map roundtrip keeps sync fields and legacy rows load', () {
    final record = _scan(3).copyWith(syncedAt: DateTime.utc(2026, 12, 16, 12));
    final restored = ScanRecord.fromMap(record.toMap());
    expect(restored.clientScanId, 'scan-3');
    expect(restored.syncedAt, DateTime.utc(2026, 12, 16, 12));
    expect(restored.isSynced, isTrue);
    expect(restored.toMap()['image_bytes'], 'AAAA');

    // Rows saved by older app versions have no sync columns.
    final legacy = ScanRecord.fromMap({
      'id': 9,
      'image_path': '/old.jpg',
      'image_bytes': null,
      'disease_name': 'Apple___Apple_scab',
      'disease_id': 'apple_scab',
      'confidence': 0.8,
      'timestamp': '2026-11-01T09:00:00.000',
      'crop_name': 'Apple',
    });
    expect(legacy.clientScanId, isNull);
    expect(legacy.syncedAt, isNull);
    expect(legacy.isSynced, isFalse);
  });
}
