import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:multi_crop_disease_detector/models/assistant_models.dart';
import 'package:multi_crop_disease_detector/models/scan_record.dart';
import 'package:multi_crop_disease_detector/services/api_service.dart';

ScanRecord _record({
  String? clientScanId = 'scan-abc-123',
  String? diseaseId = 'tomato_early_blight',
}) {
  return ScanRecord(
    clientScanId: clientScanId,
    imagePath: '/data/user/0/app/files/leaf.jpg',
    imageBytesBase64: 'AAECAwQ=',
    diseaseName: 'Tomato___Early_Blight',
    diseaseId: diseaseId,
    confidence: 0.91,
    timestamp: DateTime.utc(2026, 12, 16, 10, 30),
    cropName: 'Tomato',
  );
}

void main() {
  group('normalizeBaseUrl', () {
    test('strips trailing slashes and keeps the URL', () {
      expect(
        normalizeBaseUrl('https://api.example.com///'),
        'https://api.example.com',
      );
      expect(normalizeBaseUrl('  '), defaultBackendBaseUrl);
      expect(normalizeBaseUrl(null), defaultBackendBaseUrl);
      expect(defaultBackendBaseUrl, 'http://10.0.2.2:8000');
    });

    test('accepts local URLs with or without a scheme', () {
      expect(
        tryNormalizeBackendBaseUrl('192.168.1.20:8000/'),
        'http://192.168.1.20:8000',
      );
      expect(
        tryNormalizeBackendBaseUrl(' http://127.0.0.1:8000// '),
        'http://127.0.0.1:8000',
      );
      expect(
        tryNormalizeBackendBaseUrl('https://api.example.com'),
        'https://api.example.com',
      );
      expect(tryNormalizeBackendBaseUrl(''), isNull);
      expect(tryNormalizeBackendBaseUrl('ftp://example.com'), isNull);
      expect(tryNormalizeBackendBaseUrl('http://'), isNull);
      expect(tryNormalizeBackendBaseUrl(null), isNull);
    });

    test('updateBaseUrl switches the endpoint for subsequent requests', () async {
      late Uri requested;
      final api = ApiService(
        baseUrl: 'https://api.example.com',
        client: MockClient((request) async {
          requested = request.url;
          return http.Response('{}', 404);
        }),
      );
      api.updateBaseUrl('192.168.1.5:8000/');
      expect(api.baseUrl, 'http://192.168.1.5:8000');
      await expectLater(api.fetchHealth(), throwsA(isA<ApiException>()));
      expect(
        requested.toString(),
        'http://192.168.1.5:8000/api/v1/health',
      );
    });
  });

  group('ApiService.syncScans', () {
    test('sends metadata-only payload to /api/v1/scans/sync', () async {
      late http.Request captured;
      final client = MockClient((request) async {
        captured = request;
        return http.Response(
          jsonEncode({
            'success': true,
            'data': {
              'device_id': 'device-12345678',
              'received': 1,
              'created': 1,
              'updated': 0,
              'scans': [
                {
                  'client_scan_id': 'scan-abc-123',
                  'server_id': 7,
                  'status': 'created',
                },
              ],
            },
          }),
          200,
          headers: {'content-type': 'application/json'},
        );
      });
      final api = ApiService(
        baseUrl: 'https://api.example.com/',
        client: client,
      );

      final result = await api.syncScans(
        deviceId: 'device-12345678',
        scans: [_record()],
      );

      expect(captured.method, 'POST');
      expect(
        captured.url.toString(),
        'https://api.example.com/api/v1/scans/sync',
      );
      expect(captured.headers['content-type'], startsWith('application/json'));

      final body = jsonDecode(captured.body) as Map<String, dynamic>;
      expect(body.keys.toSet(), {'device_id', 'scans'});
      expect(body['device_id'], 'device-12345678');
      final scans = body['scans'] as List<dynamic>;
      expect(scans, hasLength(1));
      final payload = scans.single as Map<String, dynamic>;
      expect(payload.keys.toSet(), {
        'client_scan_id',
        'crop_name',
        'disease_name',
        'disease_id',
        'confidence',
        'scanned_at',
      });
      // Image bytes and local file paths must never leave the device.
      expect(payload.containsKey('image_bytes'), isFalse);
      expect(payload.containsKey('image_path'), isFalse);
      expect(captured.body.contains('AAECAwQ='), isFalse);
      expect(captured.body.contains('leaf.jpg'), isFalse);
      expect(payload['client_scan_id'], 'scan-abc-123');
      expect(payload['disease_name'], 'Tomato___Early_Blight');
      expect(payload['disease_id'], 'tomato_early_blight');
      expect(payload['confidence'], 0.91);
      expect(payload['scanned_at'], '2026-12-16T10:30:00.000Z');

      expect(result.ackedClientScanIds, ['scan-abc-123']);
      expect(result.created, 1);
      expect(result.updated, 0);
    });

    test('omits empty optional metadata and clamps confidence', () async {
      late Map<String, dynamic> payload;
      final client = MockClient((request) async {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        payload = (body['scans'] as List).single as Map<String, dynamic>;
        return http.Response(
          jsonEncode({
            'success': true,
            'data': {
              'device_id': 'device-12345678',
              'received': 1,
              'created': 0,
              'updated': 1,
              'scans': [
                {
                  'client_scan_id': payload['client_scan_id'],
                  'server_id': 1,
                  'status': 'updated',
                },
              ],
            },
          }),
          200,
        );
      });
      final api = ApiService(
        baseUrl: 'https://api.example.com',
        client: client,
      );
      final record = ScanRecord(
        clientScanId: 'scan-1',
        imagePath: '',
        diseaseName: 'Healthy',
        diseaseId: '  ',
        confidence: 1.4,
        timestamp: DateTime.utc(2026, 1, 2, 3, 4, 5),
        cropName: '  ',
      );

      final result = await api.syncScans(
        deviceId: 'device-12345678',
        scans: [record],
      );
      expect(payload['crop_name'], isNull);
      expect(payload['disease_id'], isNull);
      expect(payload['confidence'], 1.0);
      expect(result.ackedClientScanIds, ['scan-1']);
      expect(result.updated, 1);
    });

    test('requires a clientScanId before sending', () async {
      var requested = false;
      final api = ApiService(
        baseUrl: 'https://api.example.com',
        client: MockClient((_) async {
          requested = true;
          return http.Response('{}', 200);
        }),
      );
      await expectLater(
        api.syncScans(
          deviceId: 'device-12345678',
          scans: [_record(clientScanId: null)],
        ),
        throwsArgumentError,
      );
      expect(requested, isFalse);
    });

    test('maps backend error envelope to ApiException', () async {
      final api = ApiService(
        baseUrl: 'https://api.example.com',
        client: MockClient(
          (_) async => http.Response(
            jsonEncode({
              'success': false,
              'error': {
                'code': 'DATABASE_UNAVAILABLE',
                'message': 'Scan history storage is temporarily unavailable.',
              },
            }),
            503,
          ),
        ),
      );

      await expectLater(
        api.syncScans(deviceId: 'device-12345678', scans: [_record()]),
        throwsA(
          isA<ApiException>()
              .having((e) => e.code, 'code', 'DATABASE_UNAVAILABLE')
              .having((e) => e.statusCode, 'statusCode', 503)
              .having(
                (e) => e.message,
                'message',
                'Scan history storage is temporarily unavailable.',
              ),
        ),
      );
    });

    test('maps 429 with Retry-After header', () async {
      final api = ApiService(
        baseUrl: 'https://api.example.com',
        client: MockClient(
          (_) async => http.Response(
            jsonEncode({
              'success': false,
              'error': {
                'code': 'RATE_LIMITED',
                'message': 'Too many requests. Please slow down.',
              },
            }),
            429,
            headers: {'retry-after': '42'},
          ),
        ),
      );

      await expectLater(
        api.syncScans(deviceId: 'device-12345678', scans: [_record()]),
        throwsA(
          isA<ApiException>()
              .having((e) => e.code, 'code', 'RATE_LIMITED')
              .having((e) => e.retryAfterSeconds, 'retryAfter', 42),
        ),
      );
    });

    test('handles non-JSON gateway errors and network failures', () async {
      final htmlApi = ApiService(
        baseUrl: 'https://api.example.com',
        client: MockClient(
          (_) async => http.Response('<html>Bad Gateway</html>', 502),
        ),
      );
      await expectLater(
        htmlApi.fetchHealth(),
        throwsA(
          isA<ApiException>()
              .having((e) => e.code, 'code', 'HTTP_502')
              .having((e) => e.statusCode, 'statusCode', 502),
        ),
      );

      final offlineApi = ApiService(
        baseUrl: 'https://api.example.com',
        client: MockClient((_) async => throw Exception('socket closed')),
      );
      await expectLater(
        offlineApi.syncScans(deviceId: 'device-12345678', scans: [_record()]),
        throwsA(
          isA<ApiException>().having((e) => e.code, 'code', 'NETWORK_ERROR'),
        ),
      );
    });
  });

  group('ApiService.fetchHealth', () {
    test('parses healthy and degraded responses', () async {
      final healthyApi = ApiService(
        baseUrl: 'https://api.example.com',
        client: MockClient(
          (_) async => http.Response(
            jsonEncode({
              'status': 'ok',
              'service': 'Plant Health Backend',
              'version': '1.0.0',
              'timestamp': '2026-12-16T10:00:00Z',
              'checks': {
                'api': {'status': 'ok'},
                'database': {
                  'status': 'ok',
                  'detail': 'SQLite scan store ready.',
                },
                'ai_provider': {'status': 'ok', 'detail': 'provider=mock'},
              },
            }),
            200,
          ),
        ),
      );
      final healthy = await healthyApi.fetchHealth();
      expect(healthy.isOk, isTrue);
      expect(healthy.status, 'ok');
      expect(healthy.databaseStatus, 'ok');
      expect(healthy.providerDetail, 'provider=mock');

      final degradedApi = ApiService(
        baseUrl: 'https://api.example.com',
        client: MockClient(
          (_) async => http.Response(
            jsonEncode({
              'status': 'degraded',
              'service': 'Plant Health Backend',
              'version': '1.0.0',
              'checks': {
                'database': {'status': 'unavailable'},
              },
            }),
            200,
          ),
        ),
      );
      final degraded = await degradedApi.fetchHealth();
      expect(degraded.isOk, isFalse);
      expect(degraded.status, 'degraded');
      expect(degraded.databaseStatus, 'unavailable');
    });
  });

  group('ApiService.sendAssistantMessage', () {
    test('sends metadata, caps history to 20 turns and top predictions to 3', () async {
      Map<String, dynamic>? sentBody;
      final api = ApiService(
        baseUrl: 'http://192.168.1.18:8000',
        client: MockClient((request) async {
          expect(request.method, 'POST');
          expect(request.url.toString(), 'http://192.168.1.18:8000/api/v1/assistant/chat');
          sentBody = jsonDecode(request.body) as Map<String, dynamic>;
          return http.Response(
            jsonEncode({
              'success': true,
              'data': {
                'reply': 'Water at the base of the plant.',
                'language': 'en',
                'provider': 'mock',
                'suggested_questions': ['Q1', 'Q2'],
              },
            }),
            200,
          );
        }),
      );

      final history = List.generate(
        25,
        (i) => AssistantMessage(role: i.isEven ? 'user' : 'assistant', content: 'turn $i'),
      );
      final reply = await api.sendAssistantMessage(
        message: '  How to treat?  ',
        language: 'en',
        context: const AssistantContext(
          crop: 'Tomato',
          disease: 'Early Blight',
          confidence: 0.88,
          topPredictions: [
            AssistantTopPrediction(disease: 'A', confidence: 0.88),
            AssistantTopPrediction(disease: 'B', confidence: 0.07),
            AssistantTopPrediction(disease: 'C', confidence: 0.03),
            AssistantTopPrediction(disease: 'D', confidence: 0.02),
          ],
        ),
        conversationHistory: history,
      );

      expect(reply.reply, 'Water at the base of the plant.');
      expect(reply.provider, 'mock');
      expect(reply.suggestedQuestions, ['Q1', 'Q2']);
      expect(sentBody?['message'], 'How to treat?');
      expect((sentBody?['conversation_history'] as List).length, 20);
      expect(((sentBody?['context'] as Map)['top_predictions'] as List).length, 3);
    });

    test('rejects blank message without calling backend', () async {
      var called = false;
      final api = ApiService(
        baseUrl: 'http://127.0.0.1:8000',
        client: MockClient((_) async {
          called = true;
          return http.Response('{}', 200);
        }),
      );
      await expectLater(
        api.sendAssistantMessage(message: '   '),
        throwsA(isA<ApiException>().having((e) => e.code, 'code', 'EMPTY_MESSAGE')),
      );
      expect(called, isFalse);
    });
  });
}
