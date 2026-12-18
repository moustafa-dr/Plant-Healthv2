import '../models/scan_record.dart';

/// Persistent queue operations needed by [ScanSyncService].
///
/// Implemented by the platform `DatabaseService` (SQLite on mobile/desktop,
/// SharedPreferences-backed storage on web).
abstract class ScanSyncStore {
  /// Unsynced scans (oldest first), at most [limit] records.
  Future<List<ScanRecord>> getPendingScans({int limit = 100});

  Future<int> countPendingScans();

  /// Marks the given client scan ids as synced at [syncedAt].
  Future<void> markScansSynced(
    Iterable<String> clientScanIds,
    DateTime syncedAt,
  );
}
