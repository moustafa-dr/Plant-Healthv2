import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'services/language_service.dart';
import 'services/scan_sync_service.dart';
import 'services/theme_service.dart';
import 'screens/splash_screen.dart';
import 'utils/theme.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  final preferences = await SharedPreferences.getInstance();
  // Load the server URL saved from Settings (if any) before the first sync.
  await ScanSyncService().loadSavedBaseUrl();
  runApp(
    MultiProvider(
      providers: [
        ChangeNotifierProvider(create: (_) => LanguageService(preferences)),
        ChangeNotifierProvider(create: (_) => ThemeService(preferences)),
      ],
      child: const CropDiseaseApp(),
    ),
  );

  // Resume the offline-first scan-sync queue on startup. Failures are
  // harmless: pending records stay queued locally until the backend is
  // reachable again.
  unawaited(ScanSyncService().syncPending());
}

class CropDiseaseApp extends StatelessWidget {
  const CropDiseaseApp({super.key});

  @override
  Widget build(BuildContext context) {
    final language = context.watch<LanguageService>().language;
    final themeMode = context.watch<ThemeService>().themeMode;

    return MaterialApp(
      title: 'Multi Crop Disease Detector',
      debugShowCheckedModeBanner: false,
      theme: AppTheme.lightTheme,
      darkTheme: AppTheme.darkTheme,
      themeMode: themeMode,
      locale: Locale(language.code),
      supportedLocales: const [
        Locale('en'),
        Locale('ar'),
        Locale('bn'),
        Locale('ur'),
      ],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      home: const SplashScreen(),
    );
  }
}
