import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_service.dart';
import 'database_service.dart';
import 'device_identity.dart';
import 'scan_sync_store.dart';

/// Result of one [ScanSyncService.syncPending] run.
class ScanSyncOutcome {
  const ScanSyncOutcome({
    required this.syncedCount,
    required this.pendingCount,
    this.errorCode,
    this.errorMessage,
  });

  final int syncedCount;
  final int pendingCount;
  final String? errorCode;
  final String? errorMessage;

  bool get isSuccess => errorCode == null;
}

/// Offline-first scan-history sync coordinator.
///
/// Local scans are always saved first in the on-device database. [syncPending]
/// uploads pending metadata in batches, marks only acknowledged records as
/// synced and never throws: failures leave the queue intact for a later retry.
class ScanSyncService extends ChangeNotifier {
  ScanSyncService.forTesting({
    required ApiService api,
    required DeviceIdentity identity,
    required ScanSyncStore store,
  }) : _api = api,
       _identity = identity,
       _store = store;

  factory ScanSyncService() => _instance;

  static final ScanSyncService _instance = ScanSyncService.forTesting(
    api: ApiService(),
    identity: DeviceIdentity(),
    store: DatabaseService(),
  );

  /// Backend `POST /api/v1/scans/sync` accepts at most 100 scans per request.
  static const int maxBatchSize = 100;
  static const String lastSyncedStorageKey = 'last_scan_sync_at';
  static const String baseUrlStorageKey = 'backend_base_url';

  final ApiService _api;
  final DeviceIdentity _identity;
  final ScanSyncStore _store;

  bool _isSyncing = false;
  bool _isCheckingHealth = false;
  int? _pendingCount;
  DateTime? _lastSyncedAt;
  bool _lastSyncedAtLoaded = false;
  BackendHealth? _backendHealth;
  String? _healthErrorCode;
  String? _healthErrorMessage;
  Future<ScanSyncOutcome>? _activeSync;

  bool get isSyncing => _isSyncing;
  bool get isCheckingHealth => _isCheckingHealth;
  int? get pendingCount => _pendingCount;
  DateTime? get lastSyncedAt => _lastSyncedAt;
  String get baseUrl => _api.baseUrl;
  ApiService get apiService => _api;
  BackendHealth? get backendHealth => _backendHealth;
  String? get healthErrorCode => _healthErrorCode;
  String? get healthErrorMessage => _healthErrorMessage;

  /// Applies a previously saved server URL (Settings → Server URL).
  ///
  /// When no valid URL is stored, the build-time/default URL is kept.
  Future<void> loadSavedBaseUrl() async {
    try {
      final preferences = await SharedPreferences.getInstance();
      final parsed = tryNormalizeBackendBaseUrl(
        preferences.getString(baseUrlStorageKey),
      );
      if (parsed != null && parsed != _api.baseUrl) {
        _api.updateBaseUrl(parsed);
        _clearHealth();
        notifyListeners();
      }
    } catch (_) {
      // Preferences unavailable; keep the build-time/default URL.
    }
  }

  /// Changes and persists the backend URL. Returns false for an invalid URL.
  Future<bool> setBaseUrl(String? value) async {
    final parsed = tryNormalizeBackendBaseUrl(value);
    if (parsed == null) {
      return false;
    }
    final changed = parsed != _api.baseUrl;
    _api.updateBaseUrl(parsed);
    if (changed) {
      _clearHealth();
    }
    try {
      final preferences = await SharedPreferences.getInstance();
      await preferences.setString(baseUrlStorageKey, parsed);
    } catch (_) {
      // Non-fatal: the URL is still applied for this session.
    }
    notifyListeners();
    return true;
  }

  void _clearHealth() {
    _backendHealth = null;
    _healthErrorCode = null;
    _healthErrorMessage = null;
  }

  Future<void> _ensureLastSyncedAt() async {
    if (_lastSyncedAtLoaded) {
      return;
    }
    _lastSyncedAtLoaded = true;
    try {
      final preferences = await SharedPreferences.getInstance();
      final raw = preferences.getString(lastSyncedStorageKey);
      if (raw != null) {
        _lastSyncedAt = DateTime.tryParse(raw)?.toLocal();
      }
    } catch (_) {
      // Preferences unavailable (e.g. widget tests without mock values).
    }
  }

  /// Re-reads the number of pending scans from local storage.
  Future<int?> refreshPendingCount() async {
    await _ensureLastSyncedAt();
    try {
      _pendingCount = await _store.countPendingScans();
    } catch (_) {
      // Local storage unavailable; keep the last known value.
    }
    notifyListeners();
    return _pendingCount;
  }

  /// Checks backend health for the Settings status row. Never throws.
  Future<void> checkBackendHealth() async {
    if (_isCheckingHealth) {
      return;
    }
    _isCheckingHealth = true;
    notifyListeners();
    try {
      final health = await _api.fetchHealth();
      _backendHealth = health;
      _healthErrorCode = null;
      _healthErrorMessage = null;
    } on ApiException catch (error) {
      _backendHealth = null;
      _healthErrorCode = error.code;
      _healthErrorMessage = error.message;
    } catch (_) {
      _backendHealth = null;
      _healthErrorCode = 'NETWORK_ERROR';
      _healthErrorMessage = 'Could not reach the backend.';
    } finally {
      _isCheckingHealth = false;
      notifyListeners();
    }
  }

  /// Uploads all pending scans in batches of [maxBatchSize].
  ///
  /// Concurrent calls share the in-flight run. Never throws.
  Future<ScanSyncOutcome> syncPending() {
    final active = _activeSync;
    if (active != null) {
      return active;
    }
    final future = _runSync();
    _activeSync = future;
    return future.whenComplete(() {
      if (identical(_activeSync, future)) {
        _activeSync = null;
      }
    });
  }

  Future<ScanSyncOutcome> _runSync() async {
    _isSyncing = true;
    notifyListeners();
    var syncedCount = 0;
    String? errorCode;
    String? errorMessage;
    try {
      await _ensureLastSyncedAt();
      final deviceId = await _identity.getDeviceId();
      while (true) {
        final pending = await _store.getPendingScans(limit: maxBatchSize);
        if (pending.isEmpty) {
          break;
        }
        final result = await _api.syncScans(deviceId: deviceId, scans: pending);
        final pendingIds = {
          for (final scan in pending)
            if (scan.clientScanId != null) scan.clientScanId!,
        };
        final acked = result.ackedClientScanIds
            .where(pendingIds.contains)
            .toList();
        if (acked.isEmpty) {
          // Nothing acknowledged: keep the queue and stop to avoid a loop.
          errorCode = 'NO_ACKNOWLEDGEMENT';
          errorMessage = 'The server did not acknowledge the scans.';
          break;
        }
        final syncedAt = DateTime.now().toUtc();
        await _store.markScansSynced(acked, syncedAt);
        syncedCount += acked.length;
        _lastSyncedAt = syncedAt.toLocal();
      }
      if (syncedCount > 0) {
        try {
          final preferences = await SharedPreferences.getInstance();
          await preferences.setString(
            lastSyncedStorageKey,
            _lastSyncedAt!.toUtc().toIso8601String(),
          );
        } catch (_) {
          // Non-fatal: the queue itself is already updated.
        }
      }
    } on ApiException catch (error) {
      errorCode = error.code;
      errorMessage = error.message;
    } catch (_) {
      errorCode = 'SYNC_FAILED';
      errorMessage = 'Could not sync scans right now.';
    } finally {
      try {
        _pendingCount = await _store.countPendingScans();
      } catch (_) {
        // Keep last known count.
      }
      _isSyncing = false;
      notifyListeners();
    }
    return ScanSyncOutcome(
      syncedCount: syncedCount,
      pendingCount: _pendingCount ?? 0,
      errorCode: errorCode,
      errorMessage: errorMessage,
    );
  }
}
