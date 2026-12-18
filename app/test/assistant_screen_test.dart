import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:multi_crop_disease_detector/models/assistant_models.dart';
import 'package:multi_crop_disease_detector/screens/assistant_screen.dart';
import 'package:multi_crop_disease_detector/services/api_service.dart';
import 'package:multi_crop_disease_detector/services/language_service.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

Future<Widget> _wrapScreen(Widget child) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  return ChangeNotifierProvider<LanguageService>(
    create: (_) => LanguageService(prefs),
    child: MaterialApp(home: child),
  );
}

void main() {
  testWidgets('AssistantScreen sends question with scan context and shows reply', (
    tester,
  ) async {
    Map<String, dynamic>? capturedBody;
    final mockClient = MockClient((request) async {
      expect(request.url.path, '/api/v1/assistant/chat');
      capturedBody = jsonDecode(request.body) as Map<String, dynamic>;
      return http.Response(
        jsonEncode({
          'success': true,
          'data': {
            'reply': 'Remove heavily affected lower leaves and improve airflow.',
            'language': 'en',
            'provider': 'mock',
            'suggested_questions': ['When should I water?'],
          },
        }),
        200,
        headers: {'content-type': 'application/json'},
      );
    });

    final api = ApiService(
      baseUrl: 'http://127.0.0.1:8000',
      client: mockClient,
    );
    const context = AssistantContext(
      crop: 'Tomato',
      disease: 'Early Blight',
      diseaseId: 'tomato_early_blight',
      confidence: 0.91,
      topPredictions: [
        AssistantTopPrediction(disease: 'Tomato___Early_blight', confidence: 0.91),
      ],
    );

    await tester.pumpWidget(
      await _wrapScreen(AssistantScreen(scanContext: context, apiService: api)),
    );
    await tester.pumpAndSettle();

    expect(find.textContaining('Early Blight'), findsOneWidget);
    expect(find.text('What safe next steps should I take?'), findsOneWidget);

    await tester.tap(find.text('What safe next steps should I take?'));
    await tester.pumpAndSettle();

    expect(
      find.text('Remove heavily affected lower leaves and improve airflow.'),
      findsOneWidget,
    );
    expect(find.text('When should I water?'), findsOneWidget);
    expect(capturedBody?['language'], 'en');
    expect((capturedBody?['context'] as Map?)?['crop'], 'Tomato');
    expect((capturedBody?['context'] as Map?)?['disease'], 'Early Blight');
  });

  testWidgets('AssistantScreen shows retry banner on server error', (
    tester,
  ) async {
    var attempts = 0;
    final mockClient = MockClient((request) async {
      attempts++;
      if (attempts == 1) {
        return http.Response(
          jsonEncode({
            'success': false,
            'error': {'code': 'SERVICE_UNAVAILABLE', 'message': 'Server busy'},
          }),
          503,
        );
      }
      return http.Response(
        jsonEncode({
          'success': true,
          'data': {
            'reply': 'Recovered reply.',
            'language': 'en',
            'provider': 'mock',
            'suggested_questions': [],
          },
        }),
        200,
      );
    });

    final api = ApiService(
      baseUrl: 'http://127.0.0.1:8000',
      client: mockClient,
    );

    await tester.pumpWidget(await _wrapScreen(AssistantScreen(apiService: api)));
    await tester.pumpAndSettle();

    await tester.enterText(find.byType(TextField), 'Hello plant');
    await tester.tap(find.byIcon(Icons.send_rounded));
    await tester.pumpAndSettle();

    expect(find.text('Server busy'), findsOneWidget);
    expect(find.text('Retry'), findsOneWidget);

    await tester.tap(find.text('Retry'));
    await tester.pumpAndSettle();

    expect(find.text('Recovered reply.'), findsOneWidget);
    expect(attempts, 2);
  });
}
