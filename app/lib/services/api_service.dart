import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/assistant_models.dart';
import '../models/scan_record.dart';

/// Default local backend URL. `10.0.2.2` is the Android emulator's alias for
/// the host machine's loopback interface.
///
/// This app release is intended for local use: the server URL can be changed
/// at runtime in Settings, or overridden at build time with
/// `--dart-define=BACKEND_BASE_URL=http://<host>:8000`.
const String defaultBackendBaseUrl = 'http://10.0.2.2:8000';

const String backendBaseUrlFromEnvironment = String.fromEnvironment(
  'BACKEND_BASE_URL',
  defaultValue: defaultBackendBaseUrl,
);

/// Returns a normalized `http://` or `https://` base URL, or null when [value]
/// is not a usable server URL. A missing scheme defaults to `http://` so local
/// addresses like `192.168.1.20:8000` work without typing it.
String? tryNormalizeBackendBaseUrl(String? value) {
  var result = (value ?? '').trim();
  if (result.isEmpty) {
    return null;
  }
  if (!result.contains('://')) {
    result = 'http://$result';
  }
  while (result.endsWith('/')) {
    result = result.substring(0, result.length - 1);
  }
  final uri = Uri.tryParse(result);
  if (uri == null ||
      (uri.scheme != 'http' && uri.scheme != 'https') ||
      uri.host.isEmpty) {
    return null;
  }
  return result;
}

String normalizeBaseUrl(String? value) {
  return tryNormalizeBackendBaseUrl(value) ?? defaultBackendBaseUrl;
}

/// Client-safe API failure. [message] never contains raw server internals.
class ApiException implements Exception {
  const ApiException(
    this.code,
    this.message, {
    this.statusCode,
    this.retryAfterSeconds,
  });

  final String code;
  final String message;
  final int? statusCode;
  final int? retryAfterSeconds;

  @override
  String toString() => 'ApiException($code, status=$statusCode): $message';
}

class BackendHealth {
  const BackendHealth({
    required this.status,
    required this.service,
    required this.version,
    this.databaseStatus,
    this.providerDetail,
  });

  final String status;
  final String service;
  final String version;
  final String? databaseStatus;
  final String? providerDetail;

  bool get isOk => status == 'ok' && databaseStatus != 'unavailable';

  factory BackendHealth.fromJson(Map<String, dynamic> json) {
    final checks = json['checks'];
    final checksMap = checks is Map ? checks : const {};
    final database = checksMap['database'];
    final databaseMap = database is Map ? database : const {};
    final provider = checksMap['ai_provider'];
    final providerMap = provider is Map ? provider : const {};
    return BackendHealth(
      status: json['status'] as String? ?? 'unknown',
      service: json['service'] as String? ?? '',
      version: json['version'] as String? ?? '',
      databaseStatus: databaseMap['status'] as String?,
      providerDetail: providerMap['detail'] as String?,
    );
  }
}

/// Acknowledgement returned by `POST /api/v1/scans/sync`.
class ScanSyncResult {
  const ScanSyncResult({
    required this.ackedClientScanIds,
    required this.created,
    required this.updated,
  });

  final List<String> ackedClientScanIds;
  final int created;
  final int updated;
}

/// HTTP client for the Plant Health backend.
///
/// Only the endpoints the app needs are implemented: health (for the Settings
/// status row) and scan-history sync. Image bytes and local file paths are
/// never sent. Provider API keys never live in the app.
class ApiService {
  ApiService({
    String? baseUrl,
    http.Client? client,
    this.requestTimeout = const Duration(seconds: 20),
  }) : _baseUrl = normalizeBaseUrl(baseUrl ?? backendBaseUrlFromEnvironment),
       _client = client ?? http.Client();

  String _baseUrl;
  final http.Client _client;
  final Duration requestTimeout;

  String get baseUrl => _baseUrl;

  /// Changes the backend URL used for subsequent requests. Invalid or empty
  /// values fall back to [defaultBackendBaseUrl].
  void updateBaseUrl(String? value) {
    _baseUrl = normalizeBaseUrl(value);
  }

  Uri _uri(String path) => Uri.parse('$_baseUrl$path');

  Future<BackendHealth> fetchHealth() async {
    final http.Response response;
    try {
      response = await _client
          .get(
            _uri('/api/v1/health'),
            headers: const {'Accept': 'application/json'},
          )
          .timeout(requestTimeout);
    } on TimeoutException {
      throw const ApiException(
        'TIMEOUT',
        'The server took too long to respond.',
      );
    } catch (_) {
      throw const ApiException('NETWORK_ERROR', 'Could not reach the backend.');
    }

    final decoded = _tryDecodeObject(response.body);
    if (response.statusCode != 200 || decoded == null) {
      throw _errorFromResponse(response, decoded);
    }
    try {
      return BackendHealth.fromJson(decoded);
    } catch (_) {
      throw const ApiException(
        'INVALID_RESPONSE',
        'The server returned an unexpected response.',
      );
    }
  }

  Future<ScanSyncResult> syncScans({
    required String deviceId,
    required List<ScanRecord> scans,
  }) async {
    if (scans.isEmpty) {
      return const ScanSyncResult(
        ackedClientScanIds: [],
        created: 0,
        updated: 0,
      );
    }
    final payload = <String, Object?>{
      'device_id': deviceId,
      'scans': [for (final scan in scans) _scanPayload(scan)],
    };

    final http.Response response;
    try {
      response = await _client
          .post(
            _uri('/api/v1/scans/sync'),
            headers: const {
              'Content-Type': 'application/json',
              'Accept': 'application/json',
            },
            body: jsonEncode(payload),
          )
          .timeout(requestTimeout);
    } on TimeoutException {
      throw const ApiException(
        'TIMEOUT',
        'The server took too long to respond.',
      );
    } catch (_) {
      throw const ApiException('NETWORK_ERROR', 'Could not reach the backend.');
    }

    final decoded = _tryDecodeObject(response.body);
    if (response.statusCode != 200 ||
        decoded == null ||
        decoded['success'] != true) {
      throw _errorFromResponse(response, decoded);
    }

    final data = decoded['data'];
    if (data is! Map) {
      throw const ApiException(
        'INVALID_RESPONSE',
        'The server returned an unexpected response.',
      );
    }
    final dataMap = Map<String, dynamic>.from(data);
    final acked = <String>[];
    final rawScans = dataMap['scans'];
    if (rawScans is List) {
      for (final item in rawScans) {
        if (item is Map) {
          final id = item['client_scan_id'];
          final status = item['status'];
          if (id is String &&
              id.isNotEmpty &&
              (status == 'created' || status == 'updated')) {
            acked.add(id);
          }
        }
      }
    }
    return ScanSyncResult(
      ackedClientScanIds: List.unmodifiable(acked),
      created: (dataMap['created'] as num?)?.toInt() ?? 0,
      updated: (dataMap['updated'] as num?)?.toInt() ?? 0,
    );
  }

  /// Sends a question to `POST /api/v1/assistant/chat`.
  ///
  /// Only text metadata (optional crop/disease/confidence/top predictions and
  /// recent conversation turns) is sent; image bytes never leave the device.
  Future<AssistantReply> sendAssistantMessage({
    required String message,
    String? language,
    AssistantContext? context,
    List<AssistantMessage> conversationHistory = const [],
    Duration? timeout,
  }) async {
    final trimmedMessage = message.trim();
    if (trimmedMessage.isEmpty) {
      throw const ApiException('EMPTY_MESSAGE', 'Please enter a message.');
    }

    final trimmedHistory = conversationHistory.length > 20
        ? conversationHistory.sublist(conversationHistory.length - 20)
        : conversationHistory;
    final contextMap = context?.toJson();

    final payload = <String, Object?>{
      'message': trimmedMessage,
      if (language != null && language.trim().isNotEmpty)
        'language': language.trim(),
      if (contextMap != null && contextMap.isNotEmpty) 'context': contextMap,
      if (trimmedHistory.isNotEmpty)
        'conversation_history': [
          for (final turn in trimmedHistory) turn.toHistoryJson(),
        ],
    };

    final effectiveTimeout =
        timeout ??
        (requestTimeout > const Duration(seconds: 40)
            ? requestTimeout
            : const Duration(seconds: 40));

    final http.Response response;
    try {
      response = await _client
          .post(
            _uri('/api/v1/assistant/chat'),
            headers: const {
              'Content-Type': 'application/json',
              'Accept': 'application/json',
            },
            body: jsonEncode(payload),
          )
          .timeout(effectiveTimeout);
    } on TimeoutException {
      throw const ApiException(
        'TIMEOUT',
        'The assistant took too long to respond. Please try again.',
      );
    } catch (_) {
      throw const ApiException(
        'NETWORK_ERROR',
        'Could not reach the backend assistant.',
      );
    }

    final decoded = _tryDecodeObject(response.body);
    if (response.statusCode != 200 ||
        decoded == null ||
        decoded['success'] != true) {
      throw _errorFromResponse(response, decoded);
    }

    final data = decoded['data'];
    if (data is! Map) {
      throw const ApiException(
        'INVALID_RESPONSE',
        'The server returned an unexpected response.',
      );
    }
    final reply = AssistantReply.fromJson(Map<String, dynamic>.from(data));
    if (reply.reply.isEmpty) {
      throw const ApiException(
        'INVALID_RESPONSE',
        'The assistant returned an empty reply.',
      );
    }
    return reply;
  }

  /// Metadata-only payload. Deliberately omits `image_path` and `image_bytes`.
  Map<String, Object?> _scanPayload(ScanRecord scan) {
    final clientScanId = scan.clientScanId;
    if (clientScanId == null || clientScanId.isEmpty) {
      throw ArgumentError('ScanRecord.clientScanId is required for sync');
    }
    final crop = scan.cropName.trim();
    final disease = scan.diseaseName.trim();
    final diseaseId = scan.diseaseId?.trim();
    final confidence = scan.confidence.clamp(0.0, 1.0).toDouble();
    return {
      'client_scan_id': clientScanId,
      'crop_name': crop.isEmpty ? null : crop,
      'disease_name': disease.isEmpty ? 'Unknown' : disease,
      'disease_id': (diseaseId == null || diseaseId.isEmpty) ? null : diseaseId,
      'confidence': confidence,
      'scanned_at': scan.timestamp.toUtc().toIso8601String(),
    };
  }

  static Map<String, dynamic>? _tryDecodeObject(String body) {
    if (body.isEmpty) {
      return null;
    }
    try {
      final decoded = jsonDecode(body);
      if (decoded is Map) {
        return Map<String, dynamic>.from(decoded);
      }
    } catch (_) {
      // Non-JSON response (for example a reverse-proxy error page).
    }
    return null;
  }

  static ApiException _errorFromResponse(
    http.Response response,
    Map<String, dynamic>? decoded,
  ) {
    int? retryAfter;
    final header = response.headers['retry-after'];
    if (header != null) {
      retryAfter = int.tryParse(header.trim());
    }
    final error = decoded?['error'];
    if (error is Map) {
      final code = error['code'];
      final message = error['message'];
      if (code is String && code.isNotEmpty) {
        return ApiException(
          code,
          message is String && message.isNotEmpty
              ? message
              : 'The request could not be completed.',
          statusCode: response.statusCode,
          retryAfterSeconds: retryAfter,
        );
      }
    }
    if (response.statusCode == 429) {
      return ApiException(
        'RATE_LIMITED',
        'Too many requests. Please try again shortly.',
        statusCode: response.statusCode,
        retryAfterSeconds: retryAfter,
      );
    }
    if (response.statusCode == 503) {
      return ApiException(
        'SERVICE_UNAVAILABLE',
        'The server is temporarily unavailable. Please try again later.',
        statusCode: response.statusCode,
        retryAfterSeconds: retryAfter,
      );
    }
    return ApiException(
      'HTTP_${response.statusCode}',
      'The server returned an unexpected response.',
      statusCode: response.statusCode,
      retryAfterSeconds: retryAfter,
    );
  }
}
