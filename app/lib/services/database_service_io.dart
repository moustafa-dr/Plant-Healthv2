import 'package:path/path.dart' as p;
import 'package:sqflite/sqflite.dart';

import '../models/scan_record.dart';
import 'id_generator.dart';
import 'scan_sync_store.dart';

class DatabaseService implements ScanSyncStore {
  DatabaseService._internal();

  factory DatabaseService() => _instance;

  static final DatabaseService _instance = DatabaseService._internal();

  static const String _databaseName = 'scan_history.db';
  static const int _databaseVersion = 5;
  static const String _tableName = 'scans';

  Database? _database;

  Future<Database> get database async {
    final existingDatabase = _database;
    if (existingDatabase != null) {
      return existingDatabase;
    }

    final databasePath = await getDatabasesPath();
    final path = p.join(databasePath, _databaseName);

    final database = await openDatabase(
      path,
      version: _databaseVersion,
      onCreate: (db, version) async {
        await db.execute('''
          CREATE TABLE $_tableName(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            client_scan_id TEXT,
            image_path TEXT,
            image_bytes TEXT,
            disease_name TEXT,
            disease_id TEXT,
            confidence REAL,
            timestamp TEXT,
            crop_name TEXT,
            synced_at TEXT
          )
        ''');
      },
      onUpgrade: (db, oldVersion, newVersion) async {
        if (oldVersion < 2) {
          await db.execute('ALTER TABLE $_tableName ADD COLUMN crop_name TEXT');
        }
        if (oldVersion < 3) {
          await db.execute(
            'ALTER TABLE $_tableName ADD COLUMN image_bytes TEXT',
          );
        }
        if (oldVersion < 4) {
          await db.execute(
            'ALTER TABLE $_tableName ADD COLUMN disease_id TEXT',
          );
        }
        if (oldVersion < 5) {
          await db.execute(
            'ALTER TABLE $_tableName ADD COLUMN client_scan_id TEXT',
          );
          await db.execute('ALTER TABLE $_tableName ADD COLUMN synced_at TEXT');
          // Existing local scans were never synced; give each a stable id so
          // they enter the offline sync queue (id keeps them unique).
          await db.execute(
            "UPDATE $_tableName SET client_scan_id = 'legacy-' || id WHERE client_scan_id IS NULL",
          );
        }
      },
    );

    _database = database;
    return database;
  }

  Future<int> insertScan(ScanRecord scan) async {
    final db = await database;
    final stored = scan.clientScanId == null
        ? scan.copyWith(clientScanId: generateClientId('scan'))
        : scan;
    return db.insert(
      _tableName,
      stored.toMap()..remove('id'),
      conflictAlgorithm: ConflictAlgorithm.replace,
    );
  }

  Future<List<ScanRecord>> getAllScans() async {
    final db = await database;
    final rows = await db.query(_tableName, orderBy: 'timestamp DESC');
    return rows.map(ScanRecord.fromMap).toList(growable: false);
  }

  Future<int> deleteScan(int id) async {
    final db = await database;
    return db.delete(_tableName, where: 'id = ?', whereArgs: [id]);
  }

  @override
  Future<List<ScanRecord>> getPendingScans({int limit = 100}) async {
    final db = await database;
    final rows = await db.query(
      _tableName,
      where: 'synced_at IS NULL',
      orderBy: 'timestamp ASC, id ASC',
      limit: limit,
    );
    return rows.map(ScanRecord.fromMap).toList(growable: false);
  }

  @override
  Future<int> countPendingScans() async {
    final db = await database;
    final result = await db.rawQuery(
      'SELECT COUNT(*) FROM $_tableName WHERE synced_at IS NULL',
    );
    return Sqflite.firstIntValue(result) ?? 0;
  }

  @override
  Future<void> markScansSynced(
    Iterable<String> clientScanIds,
    DateTime syncedAt,
  ) async {
    final ids = clientScanIds.where((id) => id.isNotEmpty).toList();
    if (ids.isEmpty) {
      return;
    }
    final db = await database;
    final syncedAtValue = syncedAt.toUtc().toIso8601String();
    // Keep each statement well below SQLite's bound-variable limit.
    for (var start = 0; start < ids.length; start += 400) {
      final end = start + 400 < ids.length ? start + 400 : ids.length;
      final chunk = ids.sublist(start, end);
      final placeholders = List.filled(chunk.length, '?').join(',');
      await db.update(
        _tableName,
        {'synced_at': syncedAtValue},
        where: 'client_scan_id IN ($placeholders)',
        whereArgs: chunk,
      );
    }
  }

  Future<void> close() async {
    await _database?.close();
    _database = null;
  }
}
